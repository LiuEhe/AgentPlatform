"""Authorized bank review. Never accept client totals or select by a filter."""

from copy import deepcopy
from decimal import Decimal

from app.agents.due_diligence.credit import normalize_name, recognized_evidence
from app.agents.due_diligence.subagents.bank_flow.calculations.reconcile import refund_follows
from app.agents.due_diligence.subagents.bank_flow.nodes.analysis import calculate, inputs
from app.agents.due_diligence.subagents.bank_flow.schemas import IN, OTHER, OUT, REFUND, TRANSFER
from app.core.errors import AppError
from app.schemas.due_diligence import BankLink, BankScope


def require(test, message):
    if not test:
        raise AppError("INVALID_CONVERSATION_INPUT", message, 422)


def set_scope(action, accounts, rows, decision):
    selected = set(action.account_ids)
    require(
        len(selected) == len(action.account_ids) and selected <= accounts.keys(), "账户重复或已失效"
    )
    require(
        set(action.own_ids) <= selected and len(set(action.own_ids)) == len(action.own_ids),
        "我行账户须包含在本次范围内",
    )
    require(all(accounts[k]["role"] != "unverified" for k in selected), "户名或账号无法核实")
    personal = {k for k in selected if accounts[k]["role"] == "personal"}
    require(personal == action.personal.keys(), "请逐户核实个人账户授权和经营关系")
    require(
        not personal or action.flow_basis not in ("both", "inflow"),
        "个人账户只允许采用已确认的经营净回款",
    )
    keep = {
        r["id"]
        for r in rows
        if r["account_id"] in selected
        and accounts[r["account_id"]]["selected"]
        and action.personal.get(r["account_id"])
        == decision.get("personal", {}).get(r["account_id"])
    }
    for key in ("transactions", "unlinked"):
        decision[key] = {k: v for k, v in decision.get(key, {}).items() if k in keep}
    decision["links"] = {
        k: v for k, v in decision.get("links", {}).items() if k in keep and v["target"] in keep
    }
    decision.update(
        account_ids=sorted(selected),
        personal=action.personal,
        own_ids=sorted(action.own_ids),
        flow_basis=action.flow_basis,
    )


def set_link(action, rows, decision):
    source, target = rows[action.source], rows[action.target]
    links = decision.setdefault("links", {})
    if action.kind == "reset":
        require(
            action.target in source["linked_ids"]
            or links.get(action.source, {}).get("target") == action.target,
            "关联已失效",
        )
        for a, b in ((source, target), (target, source)):
            if links.get(a["id"], {}).get("target") == b["id"]:
                del links[a["id"]]
            decision.setdefault("unlinked", {})[a["id"]] = action.reason
        return
    a, b = Decimal(source["amount"]), Decimal(target["amount"])
    require(a * b < 0 and not source["linked_ids"], "请先解除已有匹配，并选择相反方向交易")
    if action.kind == "transfer":
        require(
            not target["linked_ids"]
            and a + b == 0
            and source["account_id"] != target["account_id"],
            "互转须为两个账户的等额反向交易",
        )
        require(
            not any(r.get("manual") and r["review_state"] == "excluded" for r in (source, target)),
            "请先撤销人工排除",
        )
    else:
        require(
            refund_follows(target, source)
            and not source.get("possible_transfer")
            and source["suggested"] != TRANSFER
            and target["included"]
            and source["account_id"] == target["account_id"]
            and abs(a) <= abs(Decimal(target["effective"])),
            "请核对原交易、退款先后及剩余可退金额",
        )
        require(source["review_state"] in {"pending", "included"}, "请先撤销排除再关联退款")
    links[action.source] = dict(target=action.target, kind=action.kind, reason=action.reason)
    for key in (action.source, action.target):
        decision.get("unlinked", {}).pop(key, None)


def classify(action, rows, decision):
    edits = decision.setdefault("transactions", {})
    for rid in action.transaction_ids:
        r = rows[rid]
        require(not r["linked_ids"], "已匹配交易请先解除关联")
        if action.mode == "reset":
            edits.pop(rid, None)
            decision.get("unlinked", {}).pop(rid, None)
            continue
        if action.mode == "include":
            category = IN if Decimal(r["amount"]) > 0 else OUT
            require(
                action.category is None or action.category == category, "经营类别与收付方向不符"
            )
            require(
                not r.get("possible_transfer") and r["suggested"] not in (TRANSFER, REFUND),
                "请先核实互转或关联原交易",
            )
            state = "included"
        else:
            category = action.category or "非经营收支"
            require(category in OTHER, "排除时请选择非经营类别")
            state = "excluded"
        edits[rid] = dict(state=state, category=category, reason=action.reason)


def apply_bank(action, result, previous):
    company = result["subject_key"]
    decision = deepcopy(previous.get("bank_decisions", {}).get(company, {}))
    accounts = {a["id"]: a for a in result["modules"]["bank_flow"]["accounts"]}
    rows = result["details"]["transactions"]
    if isinstance(action, BankScope):
        set_scope(action, accounts, rows, decision)
    else:
        available = {r["id"]: r for r in rows if r["review_state"] not in ("outside", "blocked")}
        linking = isinstance(action, BankLink)
        ids = [action.source, action.target] if linking else action.transaction_ids
        require(
            len(ids) == len(set(ids)) and set(ids) <= available.keys(),
            "请核对所选交易是否重复、失效或超出账户范围",
        )
        orphans = {rid for rid in ids if available[rid].get("orphan")}
        if orphans:
            decision["links"] = {
                k: v
                for k, v in decision["links"].items()
                if not (
                    (k in orphans and v["target"] not in available)
                    or (v["target"] in orphans and k not in available)
                )
            }
        if linking:
            set_link(action, available, decision)
        else:
            classify(action, available, decision)
    previous.setdefault("bank_decisions", {})[company] = decision


def matches(r, q):
    if (q.account_id and r["account_id"] != q.account_id) or (
        q.state and r["review_state"] != q.state
    ):
        return False
    if (q.start and r["date"] < q.start.isoformat()) or (q.end and r["date"] > q.end.isoformat()):
        return False
    amount = Decimal(r["amount"])
    if q.direction and (q.direction == "income") != (amount > 0):
        return False
    if (q.minimum is not None and abs(amount) < q.minimum) or (
        q.maximum is not None and abs(amount) > q.maximum
    ):
        return False
    return not q.search or any(
        q.search.casefold() in r[k].casefold() for k in ("memo", "other", "number", "id")
    )


def unpublished_page(case, materials, previous, query):
    if query.revision != case["revision"]:
        raise AppError("DUE_DILIGENCE_STALE", "案件已更新，请刷新明细", 409)
    bank = [m for m in materials if m["included"] and m.get("type_id") == "M11"]
    data = dict(
        subject_key=normalize_name(case["company_name"]), evidence=recognized_evidence(bank)
    )
    flow = calculate(**inputs(data, bank, previous))
    from app.agents.due_diligence.subagents.business.nodes import analysis as business

    data["evidence"].extend(
        recognized_evidence([m for m in materials if m.get("type_id") in business.TYPES])
    )
    business.show_allocated(
        flow, business.calculate(**business.inputs(data, materials, previous, flow))
    )
    if query.account_id:
        require(
            any(a["id"] == query.account_id for a in flow["summary"]["accounts"]),
            "请选择当前案件的账户",
        )
    filtered = [r for r in flow["transactions"] if matches(r, query)]
    offset = (query.page - 1) * query.size
    items = filtered[offset : offset + query.size]
    for item in items:
        if item["review_state"] == "pending":
            item.update(previous.get("suggestions", {}).get(item["id"], {}))
    page = dict(
        revision=case["revision"],
        items=items,
        total=len(filtered),
        page=query.page,
        size=query.size,
    )
    return page


async def query_transactions(store, actor, case_id, query):
    def review(case, materials, previous):
        return unpublished_page(case, materials, previous, query)

    return await store.transaction_page(actor, case_id, query, review)
