"""Project a read-only tax preview and apply explicit, versioned decisions."""

from pydantic import ValidationError

from app.agents.due_diligence.credit import reviewed_case_result
from app.agents.due_diligence.subagents.tax.nodes.analysis import public_summary, recalculate_tax
from app.agents.due_diligence.subagents.tax.schemas import CIT, VAT
from app.core.errors import AppError
from app.schemas.due_diligence import TaxSelection


def preview(result, materials, previous, selection):
    current = result["modules"]["tax"]
    if selection is None:
        return current
    if set(selection.subject_ids) - {s["id"] for s in current["subjects"]} or set(
        selection.tax_kinds
    ) - set(current["kinds"]):
        raise AppError("INVALID_CONVERSATION_INPUT", "请选择当前材料中的主体与税种", 422)
    return recalculate_tax(result, materials, previous, selection.model_dump())


def apply_tax(action, result, materials, previous):
    tax = preview(result, materials, previous, action.selection)
    if action.version != tax["version"]:
        raise AppError("DUE_DILIGENCE_STALE", "税务依据已变化，请刷新后核实", 409)
    partial = action.op == "tax.confirm_partial"
    if (
        not tax["selection"]["tax_kinds"]
        or tax["amount"] is None
        or (partial and not tax["missing"])
    ):
        raise AppError("INVALID_CONVERSATION_INPUT", "没有可采用的税款，或本次无需确认缺项", 422)
    decision = previous.setdefault("tax_decisions", {}).setdefault(result["subject_key"], {})
    decision.update(selection=tax["selection"], confirmation=tax["version"] if partial else None)


async def review_items(store, actor, case_id, revision, kind, page, size, raw):
    try:
        selection = TaxSelection.model_validate_json(raw) if raw is not None else None
    except ValidationError as exc:
        raise AppError("INVALID_CONVERSATION_INPUT", "请核对税务选择范围", 422) from exc

    def review(row, materials, previous):
        if row["revision"] != revision:
            raise AppError("DUE_DILIGENCE_STALE", "案件已更新，请刷新后查看", 409)
        result = reviewed_case_result(row, materials, previous)
        result["modules"]["tax"] = preview(result, materials, previous, selection)
        return result

    case = await store.read(actor, case_id, review)
    tax = case["modules"]["tax"]
    selected = tax["selection"]["subject_ids"]
    rows = []
    if kind == "checks":
        rows = tax["checks"]
    elif kind != "overview":
        rows = [
            r
            for r in tax["payments" if kind == "payments" else "filings"]
            if (not selected or r["subject_id"] in selected)
            and (kind == "payments" or r["category"] == {"vat": VAT, "cit": CIT}[kind])
        ]
    offset = (page - 1) * size
    items = rows[offset : offset + size]
    indicators = [
        r
        for r in tax["indicators"]
        if r["subject_id"] in selected and r["category"] == {"vat": VAT, "cit": CIT}.get(kind)
    ]
    ids = {eid for r in items + indicators for eid in r.get("evidence_ids", [])}
    sources = {
        r["id"]: r["file_name"] + " · " + r["locator"]
        for r in tax["payments"] + tax["filings"] + case["evidence"]
        if r["id"] in ids
    }
    return dict(
        revision=revision,
        summary=public_summary(tax),
        items=items,
        indicators=indicators,
        sources=sources,
        total=len(rows),
        page=page,
        size=size,
    )
