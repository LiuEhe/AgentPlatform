"""Validate the complete replacement allocation against the current, locked case."""

from decimal import Decimal

from app.agents.due_diligence.credit import reviewed_case_result
from app.agents.due_diligence.subagents.business.calculations.allocation import eligible
from app.agents.due_diligence.subagents.business.schemas import fmt
from app.core.errors import AppError


def require(valid, message):
    if not valid:
        raise AppError("INVALID_CONVERSATION_INPUT", message, 422)


def apply_business(action, result, previous, revision):
    data = result["business_review"]
    state = previous.setdefault("business_decisions", {}).setdefault(result["subject_key"], {})
    if action.op == "business.rank":
        require(not action.year or action.year in data["summary"]["years"], "请选择已有期间")
        state.update(year=action.year, basis=action.basis)
        return
    source = next(
        (
            s
            for s in data["items"]
            if s["id"] == action.source_id and s["source_kind"] == action.source_kind
        ),
        None,
    )
    require(source, "该笔来源未核实或已移出")
    if source["version"] != action.source_version:
        raise AppError("DUE_DILIGENCE_STALE", "来源已变化，请重新核对金额", 409)
    contracts = {c["id"]: c for c in data["contracts"]}
    remaining = Decimal(source["available"])
    ids = {r["id"] for r in source["refs"]}
    amounts = {}
    for a in action.allocations:
        c = contracts.get(a.contract_id)
        require(c and eligible(c, source), "合同主体、方向、税额口径或状态不符合")
        require(c["id"] not in amounts, "同一合同只填一行")
        value = Decimal(a.amount_yuan)
        require(value > 0, "分配金额须大于零")
        remaining -= value
        require(remaining >= 0, f"合同 {c['number']} 超出可分配金额 {fmt(-remaining)} 元")
        ids.update(r["id"] for r in c["refs"])
        amounts[c["id"]] = dict(contract_id=c["id"], amount_yuan=fmt(value), number=c["number"])
    require(set(action.evidence_ids) <= ids, "证据与本次来源或合同不符")
    edits = state.setdefault("allocations", {})
    if prior := edits.get(source["id"]):
        state.setdefault("history", []).append(prior)
    edits[source["id"]] = dict(
        source_kind=action.source_kind,
        source_id=source["id"],
        source_version=source["version"],
        number=source["number"],
        other=source["other"],
        revision=revision + 1,
        reason=action.reason,
        evidence_ids=sorted(ids),
        allocations=list(amounts.values()),
    )


def page_for(data, q):
    items = data["items"]
    contracts = data["contracts"]
    if q.kind == "contracts":
        rows = contracts
        if q.source_id:
            source = next((s for s in items if s["id"] == q.source_id), None)
            require(source, "交易或发票已失效")
            rows = [c for c in rows if eligible(c, source)]
            candidates = set(source["candidates"])
            rows.sort(key=lambda c: c["id"] not in candidates)
        if q.contract_id:
            rows = [c for c in rows if c["id"] == q.contract_id]
    elif q.kind == "allocations":
        rows = items
        if q.source_id:
            rows = [s for s in rows if s["id"] == q.source_id]
        if q.contract_id:
            rows = [
                s
                for s in rows
                if q.contract_id in s["candidates"]
                or any(a["contract_id"] == q.contract_id for a in s["allocations"])
            ]
        if q.unassigned:
            rows = [s for s in rows if Decimal(s["remaining"]) > 0]
    else:
        rows = data[q.kind]
    if q.search:
        fields = (
            "number",
            "other",
            "product",
            "contract",
            "memo",
            "direction",
            "label",
            "date",
            "period",
            "seller",
            "buyer",
            "file_name",
        )
        rows = [
            row
            for row in rows
            if any(q.search.casefold() in row.get(k, "").casefold() for k in fields)
        ]
    offset = (q.page - 1) * q.size
    return dict(
        items=rows[offset : offset + q.size],
        total=len(rows),
        page=q.page,
        size=q.size,
        revision=q.revision,
    )


async def business_items(store, actor, case_id, query):
    def review(case, materials, previous):
        if case["revision"] != query.revision:
            raise AppError("DUE_DILIGENCE_STALE", "案件已更新，请刷新经营分析", 409)
        data = reviewed_case_result(case, materials, previous)["business_review"]
        return dict(evidence=[], modules={"page": page_for(data, query)})

    view = await store.read(actor, case_id, review)
    return view["modules"]["page"]
