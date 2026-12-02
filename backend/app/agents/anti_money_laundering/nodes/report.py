"""渲染可回查的反洗钱底稿、待补清单与定稿。"""

import re
from decimal import Decimal

from app.agents.anti_money_laundering.config import FATF_TOOLKIT, RISK_REFERENCES
from app.agents.anti_money_laundering.graph.state import AmlAssessmentState
from app.agents.anti_money_laundering.schemas import AmlOutcome, EvidenceRef, FundTotal

LABELS = {
    "suspected": "存在洗钱嫌疑",
    "no_clear_suspicion": "暂未发现明显洗钱嫌疑",
    "insufficient_evidence": "证据不足",
}
DISPOSITIONS = {"explained": "已有解释", "unexplained": "尚无充分解释", "not_assessable": "待核"}


def _plain(value: str) -> str:
    text = " ".join(value.split()).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\#*_\x60\[\]|])", r"\\\1", text)


def _money(cents: int | None) -> str:
    return "待核" if cents is None else f"{Decimal(cents) / 100:,.2f} 元"


def _citation(source: EvidenceRef) -> str:
    ocr = "（OCR）" if source.ocr else ""
    return f"{_plain(source.title)} · {_plain(source.location)}{ocr}（引用 {_plain(source.id)}）"


def _flow_lines(
    title: str, totals: tuple[FundTotal, ...], evidence: dict[str, EvidenceRef],
) -> list[str]:
    lines = ["", f"## {title}", "", "按账载交易对手方归集，含退款和冲正入账。", "",
             "| 账载对手方 | 笔数 | 折人民币 | 流水行号 |", "| --- | ---: | ---: | --- |"]
    for total in totals[:8]:
        refs = "、".join(str(evidence[id_].row) for id_ in total.evidence_ids[:5])
        if total.count > 5:
            refs += f" 等 {total.count} 行"
        lines.append(
            f"| {_plain(total.label)} | {total.count} | {_money(total.cents)} | {refs} |"
        )
    if not totals:
        lines.append("| 无交易 | 0 | 0.00 元 | — |")
    elif len(totals) > 8:
        others = totals[8:]
        lines.append(f"| 其余 {len(others)} 组 | {sum(item.count for item in others)} | "
                     f"{_money(sum(item.cents for item in others))} | — |")
    return lines


def compose_outcome(state: AmlAssessmentState) -> AmlAssessmentState:
    ledger = state["ledger"]
    review = state.get("review")
    gaps = list(state["gaps"])
    gaps.extend(f"{issue.message}。{_citation(issue.source)}" for issue in ledger.issues)
    verdict = review.verdict if review and not gaps else "insufficient_evidence"
    title = {
        "suspected": "可疑交易分析草稿", "no_clear_suspicion": "反洗钱审核底稿",
        "insufficient_evidence": "反洗钱待补材料清单",
    }[verdict]
    scope = state["request"].scope
    subject = f"{_plain(scope.customer_name)}，" if scope.customer_name else ""
    lines = [
        f"# {title}", "", f"**研判结果** {LABELS[verdict]}", "",
        f"**调查范围** {subject}账户末四位 {scope.account[-4:]}，{scope.start} 至 {scope.end}",
        "", "## 流水核对", "",
    ]
    if ledger.issues:
        lines.append("流水存在待核差异，待核实后确认完整汇总。")
    else:
        lines.extend([
            f"- 笔数 {len(ledger.rows)}",
            f"- 收入 {_money(ledger.received_cents)}",
            f"- 支出 {_money(ledger.paid_cents)}",
            f"- 期初余额 {_money(ledger.opening_cents)}，期末余额 {_money(ledger.closing_cents)}",
            f"- 冲正净影响 {_money(ledger.reversal_net_cents)}",
            f"- 币种 {'、'.join(sorted({row.currency for row in ledger.rows}))}",
        ])
        lines.extend(_flow_lines("资金来源", ledger.fund_sources, state["evidence"]))
        lines.extend(_flow_lines("资金去向", ledger.fund_destinations, state["evidence"]))
        lines.extend([
            "", "账载对手方只反映本账户的直接收付对象。实际资金来源及最终受益人需另行核查。",
        ])
    lines.extend(["", "## 材料与覆盖", ""])
    if ledger.rows:
        lines.append(f"- 流水首笔 {_citation(ledger.rows[0].source)}")
        if len(ledger.rows) > 1:
            lines.append(f"- 流水末笔 {_citation(ledger.rows[-1].source)}")
    visited = set()
    for source in state["evidence"].values():
        key = (source.source_id, source.location)
        if source.kind != "xlsx" and key not in visited:
            visited.add(key)
            lines.append(f"- {_citation(source)}")
    if not ledger.issues:
        signals = [finding for finding in state["findings"] if finding.signal in RISK_REFERENCES]
        lines.extend(["", "## 公开风险类型对照", ""])
        if signals:
            for finding in signals:
                label, source, link = RISK_REFERENCES[finding.signal]
                rows = [str(state["evidence"][id_].row) for id_ in finding.evidence_ids[:12]]
                lines.append(f"- **{label}**　{_plain(finding.text)}。流水行号 {'、'.join(rows)}。"
                             f"参考 [{source}]({link})。")
        else:
            lines.append("- 当前流水未命中集中收付、代理现金、支付钱包或跨境相关指标。")
        lines.append(
            "- 拆分规避、资金骡或账户出租、贸易或服务型洗钱、地下钱庄及虚拟资产等类型，"
            f"需要交易背景或外部证据。参考 [FATF 国家洗钱风险评估工具包]({FATF_TOOLKIT})。"
        )
    if state["findings"]:
        lines.extend(["", "## 待审核事项", ""])
        items = {item.finding_id: item for item in review.items} if review else {}
        for finding in state["findings"]:
            item = items.get(finding.id)
            label = DISPOSITIONS[item.disposition] if item else "待核"
            lines.append(f"- **{label}** {_plain(finding.text)}")
            if item:
                lines.append(f"  - {_plain(item.reason)}")
            refs = dict.fromkeys((*finding.evidence_ids, *(item.evidence_ids if item else ())))
            lines.extend(f"  - {_citation(state['evidence'][ref])}" for ref in refs)
    opinions = [fact for fact in state["facts"] if fact.category == "audit_opinion"]
    if opinions:
        lines.extend(["", "## 已有审核意见", ""])
        for fact in opinions:
            citation = _citation(state["evidence"][fact.evidence_id])
            lines.append(f"- {_plain(fact.quote)}。{citation}")
    fact_gaps = [fact for fact in state["facts"] if fact.category == "gap"]
    if gaps or fact_gaps or verdict == "insufficient_evidence" or review and review.next_steps:
        lines.extend(["", "## 待补材料与核查建议", ""])
        lines.extend(f"- {gap}" for gap in dict.fromkeys(gaps))
        for fact in fact_gaps:
            citation = _citation(state["evidence"][fact.evidence_id])
            lines.append(f"- {_plain(fact.quote)}。{citation}")
        if review:
            lines.extend(f"- {_plain(item)}" for item in review.next_steps)
        if verdict == "insufficient_evidence" and not gaps and (
            not review or not review.next_steps
        ):
            lines.append("- 请补充可定位的交易凭证或能够核实交易用途的材料。")
    return {"outcome": AmlOutcome(verdict=verdict, markdown="\n".join(lines))}


def finalize_report(draft: str, draft_run_id: str, note: str) -> str:
    footer = f"\n\n**草稿运行 ID** {draft_run_id}\n\n**复核状态** 待人工复核"
    return (
        "# 反洗钱审核定稿\n\n"
        f"**复核状态** 已确认\n\n**原草稿运行 ID** {draft_run_id}\n\n"
        f"**人工复核意见** {_plain(note) if note else '确认当前草稿'}\n\n"
        f"## 原草稿正文\n\n{draft.removesuffix(footer)}"
    )


def returned_report(draft_run_id: str, note: str) -> str:
    return (
        "# 反洗钱审核退回补查\n\n"
        f"**原草稿运行 ID** {draft_run_id}\n\n**人工复核意见** {_plain(note)}\n\n"
        "请补充材料，再用「补充反洗钱审核」重新提交完整材料集合。"
    )
