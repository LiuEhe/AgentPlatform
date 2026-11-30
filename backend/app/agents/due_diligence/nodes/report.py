"""用已核验片段和确定性计算生成尽调底稿。"""

import re
from collections import defaultdict
from decimal import Decimal
from itertools import groupby

from pydantic import TypeAdapter, ValidationError

from app.agents.due_diligence.graph.state import DueDiligenceState
from app.agents.due_diligence.schemas import DueDiligenceReport
from app.core.errors import AppError
from app.schemas.conversation_turn import NonblankOutput

_LABELS = {
    "revenue": "营业收入",
    "cash_flow": "经营活动现金流量净额",
    "spot_revenue": "现货收入",
    "carrier_expense": "承运运费",
    "carrier_accrual": "承运运费补提",
}
_UNITS = {1: "", 1000: "千", 10000: "万", 1000000: "百万"}
_CURRENCIES = {"CNY": "元", "GBP": "英镑", "USD": "美元", "EUR": "欧元"}


def _escape(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+.!|<>])", r"\\\1", " ".join(text.split()))


def _format(amount: Decimal) -> str:
    formatted = f"{amount:,f}"
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted


def render_report(state: DueDiligenceState) -> str:
    scope, headers = state["request"], state["headers"]
    materials = {item.id: item for item in scope.materials}
    superseded = state["superseded"]
    cutoff = f"{scope.as_of.isoformat()}（{_escape(scope.timezone)}）"
    rows = [
        "# 尽职调查初筛底稿",
        "",
        "**初筛待复核**",
        "",
        f"调查主体　{_escape(scope.entity)}（{_escape(scope.identifier or '登记标识待核')}）",
        f"辖区及截止日　{_escape(scope.jurisdiction)} · {cutoff}",
        f"调查目的　{_escape(scope.purpose)}",
        "",
        "## 材料范围",
        "",
    ]
    for material in scope.materials:
        header = headers[material.id]
        status = state["exclusions"].get(material.id)
        if material.id in superseded:
            status = "已由 " + materials[superseded[material.id]].title + " 替换，仅供历史对照"
        available = (
            f"{header.available_on}（{'原件' if header.date_origin == 'document' else '用户确认'}）"
            if header.available_on
            else "日期未知"
        )
        rows.append(f"- {_escape(material.title)} · {available} · {_escape(status or '纳入核查')}")
    rows.extend(["", "## 核查发现", ""])
    if not scope.identifier:
        rows.append("- 主体以已确认名称核对，登记标识待补。")
    facts = sorted(
        state["verified"],
        key=lambda e: (
            e.fact.metric,
            e.fact.period,
            e.material_id,
            e.location,
            e.fact.amount,
        ),
    )
    groups = defaultdict(list)
    for index, evidence in enumerate(facts, 1):
        fact = evidence.fact
        label = _LABELS[fact.metric]
        citation = f"[E{index}]"
        title = _escape(materials[evidence.material_id].title)
        unit = _UNITS[fact.unit] + _CURRENCIES[fact.currency]
        status = "历史披露" if evidence.material_id in superseded else "已核实原件披露"
        rows.append(
            f"- {citation} {status} · {fact.period} {label} {_format(fact.amount)} {unit}"
            f" · {title}，{_escape(evidence.location)}"
        )
        groups[(fact.metric, fact.currency)].append((evidence, citation))
    segments = {item.id: item for item in state["segments"]}
    for index, disclosure in enumerate(state["disclosures"], len(facts) + 1):
        source = segments[disclosure.segment_id]
        title = _escape(materials[source.material_id].title)
        rows.append(
            f"- [E{index}] 披露线索 · {_escape(disclosure.quote)} · {title}，"
            f"{_escape(source.location)}。事项进展待复核。"
        )
    for (metric, currency), entries in groups.items():
        if metric not in {"revenue", "cash_flow"}:
            continue
        for id_, records in groupby(entries, key=lambda pair: pair[0].fact.period):
            same_period = [pair for pair in records if pair[0].material_id not in superseded]
            values = {pair[0].amount for pair in same_period}
            if len(values) > 1:
                refs = "、".join(pair[1] for pair in same_period)
                rows.append(
                    f"- 证据冲突 · {id_} {_LABELS[metric]}不同原件数值不一致，待核口径 {refs}。"
                )
            elif len({evidence.material_id for evidence, _ in same_period}) > 1:
                refs = "、".join(pair[1] for pair in same_period)
                rows.append(f"- 跨材料勾稽 · {id_} {_LABELS[metric]}一致 {refs}。")
        annual = defaultdict(list)
        for evidence, citation in entries:
            if len(evidence.fact.period) == 4 and evidence.material_id not in superseded:
                annual[evidence.fact.period].append((evidence.amount, citation))
        for year in sorted(annual, reverse=True):
            previous_year = str(int(year) - 1)
            if previous_year not in annual:
                continue
            current, previous = annual[year], annual[previous_year]
            if any(len({amount for amount, _ in values}) != 1 for values in (current, previous)):
                continue
            if previous[0][0] == 0:
                rows.append(f"- {_LABELS[metric]}上期为零，同比待复核。")
                continue
            change = (current[0][0] / previous[0][0] - 1) * 100
            refs = f"{current[0][1]}、{previous[0][1]}"
            rows.append(f"- {year} 年 {_LABELS[metric]}同比 {change:+.2f}%（{currency}，{refs}）。")
    for (metric, currency), entries in groups.items():
        if metric != "spot_revenue":
            continue
        for old, old_ref in entries:
            for new, new_ref in entries:
                if (
                    superseded.get(old.material_id) == new.material_id
                    and old.fact.period == new.fact.period
                ):
                    rows.append(
                        f"- 修订差额 {_format(old.amount - new.amount)} {_CURRENCIES[currency]}，"
                        f"采用正式修订值 {new_ref}，保留历史值 {old_ref}。"
                    )
    for (metric, currency), entries in groups.items():
        if metric != "carrier_expense":
            continue
        for close, close_ref in entries:
            for export, export_ref in entries:
                if (
                    close.material_id in superseded
                    or export.material_id in superseded
                    or headers[close.material_id].role != "monthly_report"
                    or headers[export.material_id].role != "working_export"
                    or close.fact.period != export.fact.period
                ):
                    continue
                difference = close.amount - export.amount
                for accrual, accrual_ref in groups.get(("carrier_accrual", currency), ()):
                    if (
                        accrual.fact.period == close.fact.period
                        and accrual.amount == difference
                        and accrual.material_id not in superseded
                        and headers[accrual.material_id].role == "ledger"
                    ):
                        rows.append(
                            f"- 费用差额 {_format(difference)} {_CURRENCIES[currency]}，"
                            f"与同月承运运费补提一致 {close_ref}、{export_ref}、{accrual_ref}。"
                            f"记账日 {accrual.fact.posted_on}，归属期 {accrual.fact.period}，"
                            f"发票和审批待补。"
                        )
    rows.extend(
        [
            "",
            "## 覆盖缺口与补件",
            "",
            "- 重大公开披露及监管记录以所选材料为限。补充完整公告、问询回复和适用的监管记录。",
            "- 客户集中度证据不足。请财务提供按匿名客户标识归集的收入明细和应收账龄。",
        ]
    )
    for metric in ("revenue", "cash_flow"):
        if not any(key[0] == metric for key in groups):
            rows.append(f"- {_LABELS[metric]}证据不足。请财务补充可比期间报表及原件。")
    if state["omitted"]:
        locations = [
            f"{materials[segments[item].material_id].title} {segments[item].location}"
            if item in segments
            else materials[item].title
            for item in state["omitted"]
        ]
        rows.append(
            "- 有材料片段超出本轮覆盖或无法读取，涉及 "
            + "、".join(_escape(item) for item in dict.fromkeys(locations))
            + "。"
        )
    if facts or state["disclosures"]:
        rows.extend(["", "## 证据索引", ""])
        for index, evidence in enumerate(facts, 1):
            item = materials[evidence.material_id]
            title = _escape(item.title)
            rows.append(
                f"- [E{index}] {title} · {_escape(evidence.location)} · 附件 {_escape(item.id)}"
                f" · {_escape(evidence.fact.quote[:240])}"
            )
        for index, disclosure in enumerate(state["disclosures"], len(facts) + 1):
            source = segments[disclosure.segment_id]
            item = materials[source.material_id]
            rows.append(
                f"- [E{index}] {_escape(item.title)} · {_escape(source.location)}"
                f" · 附件 {_escape(item.id)}"
            )
    return "\n".join(rows)


def assemble_report(state: DueDiligenceState) -> DueDiligenceState:
    report = render_report(state)
    try:
        TypeAdapter(NonblankOutput).validate_python(report)
    except ValidationError:
        raise AppError("AGENT_OUTPUT_TOO_LARGE", "尽调底稿超过展示上限", 502) from None
    return {"outcome": DueDiligenceReport(markdown=report)}
