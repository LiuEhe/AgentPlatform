"""Manage one editable draft for each case."""

import re
from decimal import Decimal

from app.agents.due_diligence.credit import normalize_name, reviewed_case_result
from app.agents.due_diligence.subagents.bank_flow.calculations.report import (
    RELATED_NOTES,
)
from app.agents.due_diligence.subagents.bank_flow.calculations.report import (
    SLOTS as BANK_SLOTS,
)
from app.agents.due_diligence.subagents.business.calculations.report import (
    project as project_business,
)
from app.agents.due_diligence.subagents.business.schemas import (
    RELATED,
    SALES_NOTE,
)
from app.agents.due_diligence.subagents.business.schemas import (
    SLOTS as BUSINESS_SLOTS,
)
from app.agents.due_diligence.subagents.credit_report.schemas import SLOTS as CREDIT_SLOTS
from app.agents.due_diligence.subagents.finance.calculations.inputs import (
    PERIOD_SUFFIXES,
    SCOPED_TEXT,
    TITLES,
    scoped_slot,
    slot,
)
from app.agents.due_diligence.subagents.finance.schemas import (
    FINANCIAL,
    MONEY,
    PROFIT_ITEMS,
    statement_for,
)
from app.agents.due_diligence.subagents.review_basis import mask
from app.agents.due_diligence.subagents.tax.nodes.analysis import public_summary
from app.agents.due_diligence.subagents.tax.schemas import SLOT
from app.core.errors import AppError
from app.infrastructure.documents.due_diligence_report import PHOTOS
from app.schemas.due_diligence import IMAGE_FORMATS, CreditAction, DiligenceReview
from app.services.client.due_diligence_bank import apply_bank, query_transactions
from app.services.client.due_diligence_business import apply_business, business_items
from app.services.client.due_diligence_tax import apply_tax, review_items

from .due_diligence_credit import apply_credit, credit_items
from .due_diligence_review import append_findings, apply_review, review_page


def as_wan(value):
    match = re.fullmatch(MONEY, value)
    if not match:
        return value
    return format(Decimal(match[1]) / (10000 if match[2] == "元" else 1), "f")


def draft_view(case, slots):
    fields = case.pop("fields")
    edits = case.pop("overrides")
    analysis = case.pop("analysis") or {}
    values = {}
    origins = {}
    references = {}
    conflicts = {}

    def put(key, value, source="建档", ids=()):
        if key in slots and value:
            values[key] = value
            origins[key] = source
            references[key] = ids

    for key in ["授信单位", "申请人名称"]:
        put(key, case["company_name"])
    put("授信额度", case["amount_wan"] + "万元")
    put("申请授信额度", case["amount_wan"])
    put("申请产品", case["loan_type"])
    put("主办调查人", case["customer_manager"])
    finance = case.get("modules", {}).get("finance", {})
    selected = finance.get("scopes", {}).get(finance.get("report_scope"))
    periods = selected["periods"] if selected else []
    for key, f in fields.items():
        if f["source"] == "conflict":
            title, sep, tail = key.partition("（")
            field = TITLES.get(title, title) + sep + tail
            if field in slots and field not in values:
                conflicts[field] = f["alternatives"]
                references[field] = f["evidence_ids"]
            continue
        if key == "申请授信额度" and f.get("confirmed") and f["value"]:
            amount = re.fullmatch(MONEY, f["value"])
            if amount:
                wan = Decimal(amount[1]) / (10000 if amount[2] == "元" else 1)
                put(key, format(wan, "f"), "基础尽调", f["evidence_ids"])
        if key in values or not f["value"]:
            continue
        title, _, suffix = key.partition("（")
        if suffix and "（" + suffix in PERIOD_SUFFIXES:
            key = TITLES.get(title, title) + "（" + suffix
            date_key = "利润表日期" if title in PROFIT_ITEMS else "资产负债表日期"
            idx = PERIOD_SUFFIXES.index("（" + suffix)
            if idx < len(periods):
                if date_key == "资产负债表日期":
                    put(date_key + "_第二列（" + suffix, periods[idx], "材料", f["evidence_ids"])
                elif idx == 2:
                    suffix = "上上期）"
                put(date_key + "（" + suffix, periods[idx], "材料", f["evidence_ids"])
        put(key, as_wan(f["value"]) if suffix else f["value"], "材料", f["evidence_ids"])
        if key in {"利率_借款人申请", "担保方式_借款人申请", "授信用途_借款人申请"}:
            put(key.replace("借款人申请", "授信综述"), f["value"], "材料", f["evidence_ids"])
        if key == "期限_借款人申请" and (term := re.fullmatch(r"(\d+)(年|个月|月)", f["value"])):
            put(
                "授信期限",
                str(int(term[1]) * (12 if term[2] == "年" else 1)),
                "材料",
                f["evidence_ids"],
            )
    current = periods[0] if periods else "本期"
    for m in analysis.get("metrics", []):
        if (
            m["label"] in {"资产负债率", "流动比率", "速动比率"}
            and m["period"] == current
            and m["value"] is not None
        ):
            put(m["label"], m["value"] + m["unit"], "计算", m["evidence_ids"])
    stale = {}
    for ch in analysis.get("chapters", []):
        key = ch["key"]
        put(key, ch["text"], "AI", ch["evidence_ids"])
        if selected and key in SCOPED_TEXT and not ch["text"]:
            put(key, ch["base"], "计算", ch["evidence_ids"])
        if ch.get("stale") and not ch["text"]:
            stale[key] = ch["stale"]
    if selected:
        summary = selected["modules"][-1]
        warning = "；".join(
            selected["warnings"] + [f"{r['period']} {r['message']}" for r in selected["risks"]]
        )
        if selected["missing"]:
            warning += "。请补充" + "、".join(selected["missing"])
        key = "财务经营状况整体评价"
        evaluation = "。".join(
            filter(
                None,
                [
                    summary["text"] or (values.get(key) if origins.get(key) == "AI" else ""),
                    summary["summary"],
                ],
            )
        )
        put(
            key,
            evaluation,
            "AI" if summary["text"] or origins.get(key) == "AI" else "计算",
            references.get(key, []),
        )
        for key, content in (
            ("风险分析", warning),
            ("第一还款来源评价", warning),
        ):
            if content:
                text = "。".join(filter(None, [values.get(key, ""), content]))
                put(
                    key,
                    text,
                    "AI" if origins.get(key) == "AI" else "计算",
                    references.get(key, []),
                )
    photos = {
        m["id"]
        for m in case["materials"]
        if m["included"] and m.get("type_id") not in {"M21", "M32"} and m["suffix"] in IMAGE_FORMATS
    }
    edits = {
        k: v for k, v in edits.items() if k in slots and (k not in PHOTOS or not v or v in photos)
    }
    bound = any(s["periods"] for s in finance.get("scopes", {}).values())
    if business := case.get("modules", {}).get("business"):
        for key, value in project_business(business).items():
            if key == SALES_NOTE and values.get(key):
                value = values[key] + "\n" + value
            put(key, value, origins.get(key, "计算"), references.get(key, []))
    bank = case.get("modules", {}).get("bank_flow")
    if bank:
        for key, value in bank["report"].items():
            put(key, value, "计算")
    tax = case.get("modules", {}).get("tax")
    if tax:
        case["modules"]["tax"] = public_summary(tax)
        if tax["adopted"]:
            put(SLOT, tax["amount"] + "元", "计算", tax["evidence_ids"])
            key = "对销售收入真实性的调查和判断"
            if SLOT not in edits:
                selected_tax = tax["selection"]
                note = (
                    f"纳税统计采用{'、'.join(tax['selected_names'])} "
                    f"{selected_tax['year']} 年{tax['label']}"
                    f"（{'、'.join(selected_tax['tax_kinds'])}）。"
                )
                if tax["missing"]:
                    note += "资料不全，仅含已核实记录。" + "。".join(tax["missing"]) + "。"
                if key not in edits and key in slots:
                    put(
                        key,
                        "\n".join(filter(None, [values.get(key), note])),
                        origins.get(key, "计算"),
                        [*references.get(key, []), *tax["evidence_ids"]],
                    )
                elif tax["missing"] or tax["selection"]["year"] != tax["base_year"]:
                    put(SLOT, values[SLOT] + "（" + note + "）", "计算", tax["evidence_ids"])
    credit = case.get("modules", {}).get("credit_report", {})
    for slot_name, line in credit.get("slots", {}).items():
        put(slot_name, line, "征信")
    append_findings(case, put, values, references)
    for e in case.get("evidence", []):
        if e.get("type_id") == "M05":
            e["value"] = "已隐藏" if e.get("source_field") == "住址" else mask(e["value"])
            e["text"] = e["source_field"] + "：" + e["value"]
    final = {**values, **edits}
    supplements = [*credit.get("sections", []), *credit.get("notes", [])]
    if supplements and "风险分析" in slots:
        final["风险分析"] = "\n".join(filter(None, [final.get("风险分析", ""), *supplements]))
    case["draft"] = {
        "supplements": supplements,
        "needs_scope": [key for key in slots if scoped_slot(key)] if bound and not selected else [],
        "values": final,
        "manual": edits,
        "automatic": values,
        "origins": origins,
        "conflicts": conflicts,
        "references": references,
        "stale": stale,
        "model_error": analysis.get("model_error", False),
    }
    return case


def apply_draft(case, previous, materials, request, slots, user=None):
    edits = previous.setdefault("overrides", {})
    result = reviewed_case_result(case, materials, previous)
    if request.review_actions:
        action = request.review_actions[0]
        if isinstance(action, DiligenceReview):
            apply_review(action, result, previous, user, request.revision)
        elif isinstance(action, CreditAction):
            apply_credit(action, result, materials, previous, user)
        elif action.op.startswith("business."):
            apply_business(action, result, previous, request.revision)
        elif action.op.startswith("bank_flow."):
            apply_bank(action, result, previous)
        else:
            apply_tax(action, result, materials, previous)
        return reviewed_case_result(case, materials, previous)
    current = result["modules"]["finance"]
    decisions = previous.setdefault("finance_decisions", {}).setdefault(
        normalize_name(case["company_name"]), {}
    )
    selected = current["report_scope"]
    scopes = current["scopes"]
    if request.report_scope:
        if not scopes.get(request.report_scope, {}).get("periods"):
            raise AppError("INVALID_CONVERSATION_INPUT", "请选择本案有效的报告口径", 422)
        decisions["report_scope"] = request.report_scope
    seen = set()

    def save(scope, period, label, value):
        address = (scope, period, label)
        if address in seen or period not in scopes.get(scope, {}).get("periods", []):
            raise AppError("INVALID_CONVERSATION_INPUT", "财务位置重复或口径、期间失效", 422)
        seen.add(address)
        values = decisions.setdefault("values", {}).setdefault(scope, {}).setdefault(period, {})
        if value is None:
            values.pop(label, None)
        else:
            values[label] = value.strip().removesuffix("万元")

    for change in request.finance_edits:
        if statement_for(change.label) != change.statement:
            raise AppError("INVALID_CONVERSATION_INPUT", "报表和科目不匹配", 422)
        save(
            change.scope,
            change.period,
            change.label,
            "" if change.operation == "clear" else change.value,
        )
    positions = {
        slot(label, suffix): (label, n)
        for label in FINANCIAL
        for n, suffix in enumerate(PERIOD_SUFFIXES)
    }
    photos = {
        m["id"]
        for m in materials
        if m["included"] and m.get("type_id") not in {"M21", "M32"} and m["suffix"] in IMAGE_FORMATS
    }
    for key, value in request.changes.items():
        if key not in slots:
            raise AppError("INVALID_CONVERSATION_INPUT", "未知的报告位置", 422)
        if value is not None and (
            (slots[key] == "photo" and value and value not in photos)
            or (slots[key] == "check" and value not in ("", "1"))
            or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", value)
        ):
            raise AppError("INVALID_CONVERSATION_INPUT", "请核对照片、选项或填写内容", 422)
        if value and key.endswith(PERIOD_SUFFIXES) and "日期" not in key:
            if not re.fullmatch(MONEY, value.strip().removesuffix("万元") + "万元"):
                raise AppError(
                    "INVALID_CONVERSATION_INPUT", f"{key} 请按万元填写数字，最多四位小数", 422
                )
        if key in CREDIT_SLOTS:
            edits.pop(key, None)
            state = previous.setdefault("credit_decisions", {}).setdefault(
                result["subject_key"], {}
            )
            manual = state.setdefault("manual_slots", {})
            old = manual.pop(key, None)
            if old is not None:
                state.setdefault("replaced_slots", []).append(dict(slot=key, **old))
            if value is not None:
                manual[key] = dict(
                    value=value,
                    version=result["modules"]["credit_report"]["slot_versions"][key],
                    user=str(user),
                )
            continue
        if key in BUSINESS_SLOTS or key in RELATED:
            state = previous.setdefault("business_decisions", {}).setdefault(
                result["subject_key"], {}
            )
            version = result["modules"]["business"]["version"]
            if key in BUSINESS_SLOTS:
                edits.pop(key, None)
                manual = state.setdefault("manual", {})
                if value is None:
                    manual.pop(key, None)
                else:
                    manual[key] = dict(value=value, version=version)
                continue
            versions = state.setdefault("notes", {}).setdefault(selected or "unbound", {})
            if value is None:
                versions.pop(key, None)
            else:
                versions[key] = version
        if key in BANK_SLOTS:
            edits.pop(key, None)
            bank_edits = (
                previous.setdefault("bank_decisions", {})
                .setdefault(result["subject_key"], {})
                .setdefault("manual", {})
            )
            if value is None:
                bank_edits.pop(key, None)
            else:
                bank_edits[key] = dict(
                    value=value, version=result["modules"]["bank_flow"]["version"]
                )
            continue
        if key == SLOT:
            edits.pop(key, None)
            decision = previous.setdefault("tax_decisions", {}).setdefault(
                result["subject_key"], {}
            )
            if value is None:
                decision.pop("manual", None)
            else:
                decision["manual"] = {
                    "value": value,
                    "version": result["modules"]["tax"]["version"],
                }
            continue
        target = edits
        if scoped_slot(key) and not any(s["periods"] for s in scopes.values()):
            target = decisions.setdefault("unbound", {})
        elif scoped_slot(key):
            if not selected:
                raise AppError("INVALID_CONVERSATION_INPUT", "请先选择报告口径", 422)
            if key in positions:
                label, n = positions[key]
                periods = scopes[selected]["periods"]
                if n < len(periods):
                    save(selected, periods[n], label, value)
                    continue
            target = decisions.setdefault("text", {}).setdefault(selected, {})
        if key in RELATED_NOTES:
            scope = (selected or "unbound") if scoped_slot(key) else "case"
            versions = (
                previous.setdefault("bank_decisions", {})
                .setdefault(result["subject_key"], {})
                .setdefault("notes", {})
                .setdefault(scope, {})
            )
            if value is None:
                versions.pop(key, None)
            else:
                versions[key] = result["modules"]["bank_flow"]["version"]
        if value is None:
            target.pop(key, None)
        else:
            target[key] = value
    return reviewed_case_result(case, materials, previous)


class DueDiligenceService:
    def __init__(self, store, conversations, reports):
        self.store = store
        self.conversations = conversations
        self.reports = reports

    async def read_case(self, actor, case_id):
        case = await self.store.read(actor, case_id, reviewed_case_result)
        form = await self.reports.form()
        return {**draft_view(case, form["slots"]), "layout": form}

    async def credit_items(self, actor, case_id, payload):
        return await credit_items(self.store, actor, case_id, payload)

    async def review_page(self, actor, case_id, payload):
        return await review_page(self.store, actor, case_id, payload)

    async def business_items(self, actor, case_id, payload):
        return await business_items(self.store, actor, case_id, payload)

    async def query_transactions(self, actor, case_id, payload):
        return await query_transactions(self.store, actor, case_id, payload)

    async def review_items(self, actor, case_id, revision, kind, page, size, selection):
        return await review_items(self.store, actor, case_id, revision, kind, page, size, selection)

    async def start_run(self, actor, case_id, request):
        return await self.conversations.submit_diligence(actor, str(case_id), request)

    async def save_draft(self, actor, case_id, request):
        form = await self.reports.form()

        def apply(case, previous, materials, payload):
            return apply_draft(
                case, previous, materials, payload, form["slots"], actor.user.user_id
            )

        case = await self.store.save_draft(actor, case_id, request, apply, reviewed_case_result)
        return draft_view(case, form["slots"])
