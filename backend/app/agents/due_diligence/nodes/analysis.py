"""Build a revision-bound investigation from evidence, not from model arithmetic."""

import hashlib
import json
import re
from collections import defaultdict
from decimal import Decimal

from app.agents.due_diligence.calculations.financial import financial, metric
from app.agents.due_diligence.calculations.ledger import CATEGORIES, ledger
from app.agents.due_diligence.calculations.reconciliation import compare
from app.agents.due_diligence.credit import scoped_sources
from app.core.errors import AppError


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def analyze(case, result, old):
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
    overrides = {k: v for k, v in settings.get("transactions", {}).items() if k in ids}
    rows, totals, monthly, parties, warnings = ledger(usable, overrides)
    metrics = financial(usable, result["fields"], invalid) + totals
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
                    message="请在企业分析中完成图像原件核验。",
                    blocking=True,
                )
            )
            result["formal_ready"] = False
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
    compare(usable, rows, metrics, case["company_name"], ask)
    for m in metrics:
        m["id"] = "m" + digest([m["period"], m["label"]])[:12]
    confirmed = {
        k: v["value"]
        for k, v in result["fields"].items()
        if v.get("confirmed") and v["evidence_ids"]
    }
    fingerprint = digest(
        [case["company_name"], str(case["amount_wan"]), sorted(ids), metrics, confirmed, overrides]
    )
    same = fingerprint == old.get("analysis", {}).get("fingerprint")
    if not same:
        result.pop("suggestions", None)
    edits = settings.get("chapters", {}) if same else {}
    narratives = old.get("narratives", {}) if same else {}
    decisions = {
        "transactions": overrides,
        "questions": {
            k: {"text": q["text"], "status": q["status"]}
            for k, q in questions.items()
            if q["text"] or q["status"] != "待核实"
        },
        "chapters": edits,
    }
    if same:
        for row in rows["transactions"]:
            if hint := old.get("suggestions", {}).get(row["id"]):
                row.update(hint)

    chapters = []

    def section(key, pattern="", fields=(), notes=""):
        selected = [
            m
            for m in metrics
            if m["value"] is not None and pattern and re.search(pattern, m["label"])
        ][:12]
        lines = [f"{m['period']} {m['label']} {m['value']}{m['unit']}" for m in selected]
        refs = [eid for m in selected for eid in m["evidence_ids"]]
        for field in fields:
            if field in confirmed:
                lines.append(f"{field}：{confirmed[field]}")
                refs += result["fields"][field]["evidence_ids"]
        if not lines and not notes:
            return
        default = "；".join(lines) + ("。" if lines else "") + notes
        text = edits.get(key, {}).get("text", narratives.get(key, ""))
        chapters.append(
            dict(
                key=key,
                base=default,
                text=text,
                confirmed=edits.get(key, {}).get("confirmed", False),
                evidence_ids=list(dict.fromkeys(refs)),
                metric_ids=[m["id"] for m in selected],
            )
        )

    section(
        "借款人基本情况", fields=("申请人名称", "实际控制人", "主要股东", "注册资本", "经营范围")
    )
    section("主要产品及经营模式", fields=("主要产品", "经营范围", "主要股东"))
    section(
        "财务经营状况整体评价", "营业收入$|增长率|净利润$|比率|负债率|周转天数|利率|现金流量净额"
    )
    section(
        "对销售收入真实性的调查和判断"
        if case["template_code"] == "template3"
        else "营业额交叉检验",
        "营业收入$|开票|回款|差额",
        notes="按所提供明细列示，开票、回款与会计收入的口径需分别核实。" if totals else "",
    )
    section("主要结算情况", "经营回款|经营支出|贷款入账|待分类|退款冲正")
    section("征信及涉诉核验", fields=("借款人征信情况及不良记录", "借款人涉诉情况"))
    section(
        "需求合理性分析" if case["template_code"] == "template3" else "资金需求测算及还款来源分析",
        "营业成本$|经营支出",
        ("授信用途_借款人申请", "申请授信额度"),
    )
    section("第一还款来源评价", "净利润$|经营回款|现金流量净额")
    section("风险分析", notes="请结合所列调查事项及原件核实风险。")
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


def apply_analysis_edit(case, previous, materials, edit):
    from app.agents.due_diligence.credit import reviewed_case_result

    if case["phase"] not in {"review", "generated"}:
        raise AppError("DUE_DILIGENCE_NOT_READY", "请先重新评估材料", 409)
    result = reviewed_case_result(case, materials, previous)
    analysis = result["analysis"]
    decisions = result["decisions"]
    invalid = AppError("INVALID_CONVERSATION_INPUT", "请检查调查事项、说明或交易分类", 422)
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]|\{\{|\}\}", edit.text):
        raise invalid
    if edit.kind == "transaction":
        item = next(
            (
                r
                for r in result["details"]["transactions"]
                if r["id"] == edit.key and not r.get("excluded")
            ),
            None,
        )
        if not item or edit.text not in CATEGORIES:
            raise invalid
        if (
            edit.text in {"经营回款", "贷款入账"}
            and Decimal(item["amount"]) <= 0
            or edit.text == "经营支出"
            and Decimal(item["amount"]) >= 0
        ):
            raise invalid
        decisions["transactions"][edit.key] = edit.text
    elif edit.kind == "question":
        if not any(q["key"] == edit.key for q in analysis["questions"]) or (
            edit.status != "待核实" and not edit.text
        ):
            raise invalid
        decisions["questions"][edit.key] = {"text": edit.text, "status": edit.status}
    else:
        item = next((ch for ch in analysis["chapters"] if ch["key"] == edit.key), None)
        plain = edit.text
        if item:
            for m in analysis["metrics"]:
                if m["id"] in item["metric_ids"]:
                    plain = plain.replace(
                        f"（{m['period']} {m['label']} {m['value']}{m['unit']}）", ""
                    )
        if not item or re.search(r"[\d%％]", plain):
            raise AppError(
                "INVALID_CONVERSATION_INPUT", "数值由原件或公式填入，请仅编辑文字说明", 422
            )
        decisions["chapters"][edit.key] = {"text": edit.text, "confirmed": edit.confirmed}
    return reviewed_case_result(case, materials, result)


def report_analysis(result, kind):
    analysis = result.get("analysis", {})
    output = {}
    for chapter in analysis.get("chapters", []):
        if kind == "formal" and not chapter["confirmed"]:
            continue
        output[chapter["key"]] = {
            "value": chapter["base"] + chapter["text"],
            "source": "人工确认分析" if chapter["confirmed"] else "分析草稿",
            "evidence_ids": chapter["evidence_ids"],
        }
    risks = [q for q in analysis.get("questions", []) if q["title"] == "征信及司法风险"]
    if not analysis:
        risks = [
            {
                "reason": issue["message"],
                "status": "待核实",
                "text": "",
                "evidence_ids": [issue["evidence_id"]],
            }
            for issue in result["issues"]
            if issue["code"] == "CREDIT_RISK"
        ]
    if risks:
        slot = output.setdefault(
            "风险分析", {"value": "", "source": "风险披露", "evidence_ids": []}
        )
        for risk in risks:
            status = "尚待调查人核实" if risk["status"] == "待核实" else risk["status"]
            slot["value"] += f"\n{risk['reason']}（{status}）{risk['text']}"
            slot["evidence_ids"].extend(risk["evidence_ids"])
    if kind == "formal":
        confirmed = {ch["key"] for ch in analysis.get("chapters", []) if ch["confirmed"]}
        if "财务经营状况整体评价" in confirmed:
            for m in analysis["metrics"]:
                if m["label"] in {"资产负债率", "流动比率"} and m["value"] is not None:
                    output.setdefault(
                        m["label"],
                        {
                            "value": m["value"] + m["unit"],
                            "source": "程序复算",
                            "evidence_ids": m["evidence_ids"],
                        },
                    )
    return output
