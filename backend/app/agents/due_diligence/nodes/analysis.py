"""Build a revision-bound investigation from evidence, not from model arithmetic."""

import hashlib
import json
import re
from collections import defaultdict
from decimal import Decimal

from app.agents.due_diligence.calculations.financial import metric
from app.agents.due_diligence.calculations.ledger import ledger
from app.agents.due_diligence.calculations.reconciliation import compare
from app.agents.due_diligence.credit import scoped_sources
from app.agents.due_diligence.subagents.finance.calculations.inputs import manual_data
from app.agents.due_diligence.subagents.finance.calculations.metrics import financial


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def analyze(case, result, old, flow):
    evidence = scoped_sources(result["evidence"], case["company_name"])
    invalid = {
        issue.get("material_id")
        for issue in result["issues"]
        if issue["code"]
        in {
            "SUBJECT_MISMATCH",
            "SUBJECT_UNVERIFIED",
            "PARTIAL_MATERIAL",
            "MATERIAL_INCOMPLETE",
            "MATERIAL_UNVERIFIED",
        }
    }
    usable = [e for e in evidence if e["material_id"] not in invalid]
    settings = old.get("decisions", {})
    ids = {e["id"] for e in usable}
    business = result["business_review"]
    from ..subagents.business.nodes.analysis import show_allocated

    show_allocated(flow, business)
    rows, totals, monthly, parties, warnings = ledger(business["invoices"], flow)
    manual = result["scope_overrides"]
    finance = result["modules"]["finance"]
    selected = finance["scopes"].get(finance["report_scope"])
    metrics = (
        selected["metrics"]
        if selected
        else []
        if any(scope["periods"] for scope in finance["scopes"].values())
        else financial(manual_data(manual))
    ) + totals
    lookup = {(m["period"], m["label"]): m for m in metrics if m["value"] is not None}
    questions = {}

    def ask(title, reason, action, refs):
        key = digest([title, reason, sorted(set(refs))])
        previous = settings.get("questions", {}).get(key, {})
        questions[key] = dict(
            key=key,
            title=title,
            reason=reason,
            action=action,
            evidence_ids=list(dict.fromkeys(refs)),
            status=previous.get("status", "待核实"),
            text=previous.get("text", ""),
        )

        return questions[key]

    # The transcription of an image is not independent evidence for its own accuracy.
    result["issues"] = [i for i in result["issues"] if i["code"] != "IMAGE_REVIEW_REQUIRED"]
    by_image = defaultdict(list)
    for e in usable:
        if e.get("quality") == "vision" or (e.get("quality") == "ocr" and e.get("detail")):
            by_image[e["material_id"]].append(e)
    for mid, items in by_image.items():
        question = ask(
            "图像原件核验",
            items[0]["file_name"],
            "请打开原件，逐项核实主体、证件号码、金额与表格行列。核对无误后填写说明并选已解决。",
            [e["id"] for e in items],
        )
        question["material_id"] = mid
        if question["status"] != "已解决":
            result["issues"].append(
                dict(
                    code="IMAGE_REVIEW_REQUIRED",
                    material_id=mid,
                    message="请对照图像原件核验。",
                    blocking=True,
                )
            )

    grouped = defaultdict(list)
    for message, eid in warnings:
        grouped[message].append(eid)
    for message, refs in grouped.items():
        ask("明细核对", message, "请核对账户、交易方向、重复编号及原件覆盖范围。", refs)
    for issue in result["issues"]:
        if issue["code"] == "CREDIT_RISK":
            ask(
                "征信及司法风险",
                issue["message"],
                "请补充最新查询结果、结清或履行情况。",
                [issue["evidence_id"]],
            )
    for period in sorted({p for p, _ in lookup}, reverse=True):
        for first, second, action in (
            ("营业收入", "销项开票不含税金额", "请核实未开票收入、退款及跨期确认情况。"),
            ("营业收入", "经营回款金额", "请核对含税口径、结算账户覆盖、应收账款及期后回款。"),
            ("营业成本", "进项开票不含税金额", "请核实采购入库与成本结转期间。"),
            ("营业成本", "经营支出金额", "请核实付款账期和支出用途。"),
        ):
            left, right = lookup.get((period, first)), lookup.get((period, second))
            if left and right and second in {"经营回款金额", "经营支出金额"}:
                ask(
                    f"{period} {first}与{second}待核对",
                    f"财报 {left['value']} 元，已核实流水 {right['value']} 元。"
                    "请先对齐含税、账期与账户范围。",
                    action,
                    [*left["evidence_ids"], *right["evidence_ids"]],
                )
                continue
            if left and right:
                diff = Decimal(left["value"]) - Decimal(right["value"])
                label = f"{first}与{second}差额"
                m = metric(
                    label,
                    period,
                    f"{first} − {second}，仅所提供明细，口径可能不同",
                    "元",
                    [left, right],
                    diff,
                )
                metrics.append(m)
                if diff:
                    ask(
                        f"{period} {label}",
                        f"差额 {m['value']} 元，仅按所提供明细对照。",
                        action,
                        m["evidence_ids"],
                    )
            elif left and first == "营业收入" and period.isdigit():
                ask(
                    f"{period} 缺少可比的{second}",
                    "当前资料不足以进行同期交叉核验。",
                    action,
                    left["evidence_ids"],
                )
        for key in ("经营活动产生的现金流量净额", "净利润", "营业收入增长率"):
            m = lookup.get((period, key))
            if m and Decimal(m["value"]) < 0:
                ask(
                    f"{period} {key}为负",
                    m["value"] + m["unit"],
                    "请核实经营变化原因及偿债资金安排。",
                    m["evidence_ids"],
                )
        d = lookup.get((period, "净利润增长率"))
        r = lookup.get((period, "营业收入增长率"))
        if d and r and Decimal(d["value"]) < 0 < Decimal(r["value"]):
            ask(
                period + " 增收但利润下降",
                "收入增长与利润变化方向相反。",
                "请核实成本及费用变动。",
                d["evidence_ids"] + r["evidence_ids"],
            )
    compare(usable, metrics, ask)
    from ..calculations.business_checks import cross_checks
    from ..subagents.business.schemas import RELATED

    business["cross_checks"] = cross_checks(result, business, metrics)
    business["summary"]["check_count"] = len(business["cross_checks"])
    for contract in business["contracts"]:
        if contract["warnings"]:
            ask(
                "购销合同待核实 · " + (contract["number"] or contract["file_name"]),
                "，".join(contract["warnings"]),
                "在经营分析中核对合同、发票及收付款，补充履约凭证。",
                [contract["id"], *[a["source_id"] for a in contract["links"]]],
            )
    for m in metrics:
        m.setdefault("id", "m" + digest([m["period"], m["label"]])[:12])
    confirmed = {
        k: v["value"]
        for k, v in result["fields"].items()
        if v.get("confirmed") and v["evidence_ids"]
    }
    fingerprint = digest(
        [
            case["company_name"],
            str(case["amount_wan"]),
            sorted(ids),
            metrics,
            confirmed,
            flow["summary"]["version"],
            business["summary"]["version"],
        ]
    )
    same = fingerprint == old.get("analysis", {}).get("fingerprint")
    if not same:
        result.pop("suggestions", None)
    previous = {c["key"]: c for c in old.get("analysis", {}).get("chapters", [])}
    if old.get("modules", {}).get("finance", {}).get("report_scope") != finance["report_scope"]:
        previous = {}
    narratives = {}
    decisions = {
        "questions": {
            k: {"text": q["text"], "status": q["status"]}
            for k, q in questions.items()
            if q["text"] or q["status"] != "待核实"
        },
        "chapters": {},
    }
    hints = {}
    for row in rows["transactions"]:
        if row["review_state"] == "pending" and (hint := old.get("suggestions", {}).get(row["id"])):
            row.update(hint)
            hints[row["id"]] = hint
    result["suggestions"] = hints

    chapters = []

    def section(key, pattern="", fields=(), notes=""):
        selected = [
            m
            for m in metrics
            if m["value"] is not None and pattern and re.search(pattern, m["label"])
        ][:24]
        lines = [f"{m['period']} {m['label']} {m['value']}{m['unit']}" for m in selected]
        refs = [eid for m in selected for eid in m["evidence_ids"]]
        for field in fields:
            if field in confirmed:
                lines.append(f"{field}：{confirmed[field]}")
                refs += result["fields"][field]["evidence_ids"]
        if not lines and not notes and key not in previous:
            return
        default = "；".join(lines) + ("。" if lines else "") + notes
        signature = digest(
            [
                case["company_name"],
                str(case["amount_wan"]),
                selected,
                refs,
                lines,
                finance["report_scope"],
                business["summary"]["version"] if key in RELATED else None,
            ]
        )
        prior = previous.get(key, {})
        text = old.get("narratives", {}).get(key, "") if prior.get("signature") == signature else ""
        if text:
            narratives[key] = text
        stale = "" if text else (prior.get("text") or prior.get("stale", ""))
        chapters.append(
            dict(
                key=key,
                base=default,
                text=text,
                confirmed=False,
                signature=signature,
                stale=stale,
                evidence_ids=list(dict.fromkeys(refs)),
                metric_ids=[m["id"] for m in selected],
            )
        )

    if selected:
        section("主要财务科目", "资产总计|负债合计|营业收入$|净利润$|应收账款$|存货$")
    section("经营情况总体分析及评价（应有明确的结论）", "营业收入|经营回款|净利润")
    section(
        "财务经营状况整体评价", "营业收入$|增长率|净利润$|比率|负债率|周转天数|利率|现金流量净额"
    )
    section("分析主营业务收入与上年变化及原因", "营业收入")
    section("对销售收入真实性的调查和判断", "营业收入$|开票|回款|差额")
    section("需求合理性分析", "营业成本$|经营支出")
    section("第一还款来源评价", "净利润$|经营回款|现金流量净额")
    section("风险分析", "负债率|增长率|比率|差额|净利润")
    result.update(
        analysis=dict(
            model_error=bool(same and old.get("analysis", {}).get("model_error")),
            version="1",
            fingerprint=fingerprint,
            metrics=metrics,
            monthly=monthly,
            parties=parties,
            questions=list(questions.values()),
            chapters=chapters,
            counts={k: len(v) for k, v in rows.items()},
        ),
        decisions=decisions,
        narratives=narratives,
        details=rows,
    )
    return result
