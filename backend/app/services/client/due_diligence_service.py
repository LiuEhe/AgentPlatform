"""Manage one editable draft for each case."""

import re
from decimal import Decimal

from app.agents.due_diligence.credit import MONEY, PROFIT_ITEMS, _periods, reviewed_case_result
from app.agents.due_diligence.nodes.analysis import PERIOD_SUFFIXES, TITLES
from app.core.errors import AppError
from app.infrastructure.documents.due_diligence_report import PHOTOS
from app.schemas.due_diligence import IMAGE_FORMATS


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
    periods = _periods([e for e in case["evidence"] if e.get("reviewable")])
    for key, f in fields.items():
        if f["source"] == "conflict":
            title, sep, tail = key.partition("（")
            field = TITLES.get(title, title) + sep + tail
            if field in slots and field not in values:
                conflicts[field] = f["alternatives"]
                references[field] = f["evidence_ids"]
            continue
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
    current = periods[0].removesuffix("年") if periods else "本期"
    current = re.sub(r"年(\d+)月$", lambda m: f"-{int(m[1]):02}", current)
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
        if ch.get("stale") and not ch["text"]:
            stale[key] = ch["stale"]
    photos = {m["id"] for m in case["materials"] if m["included"] and m["suffix"] in IMAGE_FORMATS}
    edits = {
        k: v for k, v in edits.items() if k in slots and (k not in PHOTOS or not v or v in photos)
    }
    case["draft"] = {
        "values": {**values, **edits},
        "manual": edits,
        "automatic": values,
        "origins": origins,
        "conflicts": conflicts,
        "references": references,
        "stale": stale,
        "model_error": analysis.get("model_error", False),
    }
    return case


def apply_draft(case, previous, materials, request, slots):
    edits = previous.setdefault("overrides", {})
    photos = {m["id"] for m in materials if m["included"] and m["suffix"] in IMAGE_FORMATS}
    for key, value in request.changes.items():
        if key not in slots:
            raise AppError("INVALID_CONVERSATION_INPUT", "未知的报告位置", 422)
        if value is None:
            edits.pop(key, None)
            continue
        if (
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
        edits[key] = value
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

    async def start_run(self, actor, case_id, request):
        return await self.conversations.submit_diligence(actor, str(case_id), request)

    async def save_draft(self, actor, case_id, request):
        form = await self.reports.form()

        def apply(case, previous, materials, payload):
            return apply_draft(case, previous, materials, payload, form["slots"])

        case = await self.store.save_draft(actor, case_id, request, apply, reviewed_case_result)
        return draft_view(case, form["slots"])
