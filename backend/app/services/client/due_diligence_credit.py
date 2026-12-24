"""Case-scoped actions for verified credit facts. Never accept a client-computed risk or balance."""

from datetime import UTC, date, datetime
from decimal import Decimal

from app.agents.due_diligence.credit import reviewed_case_result
from app.agents.due_diligence.subagents.credit_report.nodes.analysis import DEFAULTS
from app.agents.due_diligence.subagents.credit_report.nodes.subjects import full_id, groups
from app.agents.due_diligence.subagents.credit_report.schemas import fmt, key, money
from app.core.errors import AppError


def require(ok, message):
    if not ok:
        raise AppError("INVALID_CONVERSATION_INPUT", message, 422)


def current(ok):
    if not ok:
        raise AppError("DUE_DILIGENCE_STALE", "案件或征信依据已变更，请刷新并核对", 409)


def apply_credit(action, result, materials, previous, user):
    a = action
    company = result["subject_key"]
    state = previous.setdefault("credit_decisions", {}).setdefault(company, {})
    subjects = result["modules"]["credit_report"]["subjects"]
    sid = a.subject_id
    s = next((p for p in subjects if p["id"] == sid), None)
    require(s, "主体不属于当前案件")
    detail = result["credit_detail"][sid]
    event = dict(
        user=str(user),
        time=datetime.now(UTC).isoformat(),
        kind=a.kind,
        subject=sid,
        opinion=a.opinion,
    )

    def save(group, ref, **data):
        state.setdefault(group, {})[ref] = {**data, **event}

    if a.kind == "credit_policy":
        state["policy"] = {k: getattr(a, k) for k in DEFAULTS}
    elif a.kind == "credit_bind_subject":
        require(not s["conflict"] and a.opinion and a.roles, "请核实主体、角色与关联依据")
        group = groups(materials, company, state)[0]
        p = group[sid]
        require(("申请企业" not in a.roles) == p["person"], "企业和个人角色不能混用")
        require(p["person"] or len(a.roles) == 1, "申请企业不能兼任个人角色")
        if a.target:
            target = group.get(a.target)
            require(
                target
                and target["bound"]
                and target["person"] == p["person"]
                and target["raw_name"] == p["raw_name"],
                "请核实关联目标",
            )
            require(
                not all(full_id(x["identity"]) for x in (p, target))
                or p["identity"] == target["identity"],
                "证件不一致",
            )
        for r in s["reports"]:
            save(
                "bindings",
                r["id"],
                roles=sorted(set(a.roles)),
                personal=p["person"],
                target=a.target,
            )
    elif a.kind == "credit_authorize":
        require(s["bound"] and not s["conflict"], "请先核实报告主体")
        require(
            bool(a.document) != bool(a.reference)
            and (not a.document or a.document in s["choices"]),
            "请选择匹配的授权书或登记外部归档编号",
        )
        require(
            a.agency
            and a.purpose
            and a.scope
            and a.opinion
            and a.since
            and a.until
            and a.since <= date.today() <= a.until,
            "请核实授权机构、用途、范围、有效期与依据",
        )
        p = groups(materials, company, state)[0][sid]
        save(
            "auth",
            sid,
            document=a.document,
            identity=key(p["raw_name"], p["identity"]),
            reference=a.reference,
            agency=a.agency,
            purpose=a.purpose,
            scope=a.scope,
            since=a.since.isoformat(),
            until=a.until.isoformat(),
            external=a.external,
        )
    elif a.kind == "credit_revoke":
        save("auth", sid, revoked=True)
    else:
        require(s["authorized"], "请先核实征信授权")
        if a.kind == "credit_select_report":
            require(
                a.opinion
                and any(
                    r["id"] == a.report_id
                    and r["issued"]
                    and r["issued"] <= date.today().isoformat()
                    for r in s["reports"]
                ),
                "请选择有效版本并填写原因",
            )
            save("selected", sid, id=a.report_id, versions=s["versions"])
        elif a.kind == "credit_accept_stale":
            require(s.get("expired") and a.opinion, "请核实时效并填写原因")
            current(a.report_id == s["report_id"] and a.basis_version == s["expiry_basis"])
            state.setdefault("accepted", {})[a.report_id] = a.basis_version
        elif a.kind == "credit_review_risks":
            risks = {r["id"]: r for r in detail["risks"]}
            require(a.items and len({i.id for i in a.items}) == len(a.items), "不得为空或重复复核")
            for item in a.items:
                r = risks.get(item.id)
                require(r and r["state"] == "pending", "请核实风险归属和状态")
                current(r["basis_version"] == item.basis_version)
                require(
                    r["severity"] != "high" or len(a.items) == 1 and a.opinion,
                    "高风险须逐项填写调查意见",
                )
            for item in a.items:
                save("reviews", item.id, basis_version=item.basis_version)
        elif a.kind == "credit_revoke_section":
            state.setdefault("sections", {}).pop(sid, None)
        else:
            current(a.basis_version and a.basis_version == s.get("basis_version"))
            if a.kind == "credit_confirm_section":
                require(a.text and s["eligible"], "请先核实报告版本、时效和摘要内容")
                save("sections", sid, text=a.text, basis_version=a.basis_version)
            elif a.kind == "credit_correct_fact":
                e = next(
                    (
                        x
                        for x in detail["evidence"]
                        if x["id"] == a.evidence_id and x["report_id"] == s["report_id"]
                    ),
                    None,
                )
                require(
                    e
                    and a.field in e["fields"]
                    and a.field
                    in {
                        "余额",
                        "额度",
                        "汇总余额",
                        "已用",
                        "当前逾期",
                        "逾期",
                        "担保余额",
                        "本金",
                        "利息",
                        "费用",
                    }
                    and money(a.value) is not None
                    and a.opinion,
                    "请输入有效金额和原件核实依据",
                )
                state.setdefault("edits", {}).setdefault(e["id"], {})[a.field] = a.value
            elif a.kind == "credit_split_payment":
                row = next(
                    (x for c in detail["checks"] for x in c["changes"] if x["id"] == a.evidence_id),
                    None,
                )
                numbers = [money(v) for v in (a.principal, a.interest, a.fee)]
                require(
                    row
                    and a.opinion
                    and None not in numbers
                    and sum(numbers) == abs(Decimal(row["amount"])),
                    "请核对依据，本金、利息及费用合计须与实际金额相符",
                )
                save(
                    "payments",
                    row["id"],
                    principal=fmt(numbers[0]),
                    interest=fmt(numbers[1]),
                    fee=fmt(numbers[2]),
                )
    state.setdefault("history", []).append(
        {**event, "action": a.model_dump(mode="json", exclude_unset=True)}
    )


def page_for(result, q):
    detail = result["credit_detail"].get(q.subject_id)
    require(detail, "请核实主体")
    selected = q.report_id
    if selected:
        require(any(x["id"] == selected for x in detail["reports"]), "请核实报告版本")
    entries = detail[q.kind.removeprefix("credit_")]
    if q.evidence_ids:
        wanted = set(q.evidence_ids)
        entries = [item for item in entries if item["id"] in wanted]
    rows = [
        x
        for x in entries
        if (not selected or x.get("report_id", selected) == selected)
        and (not q.account_id or x.get("account_id") == q.account_id)
        and (not q.severity or x.get("severity") == q.severity)
        and (not q.state or x.get("state") == q.state)
        and (not q.period or x.get("month", x.get("date", "")).startswith(q.period))
    ]
    offset = (q.page - 1) * q.size
    return dict(
        items=rows[offset : offset + q.size],
        revision=q.revision,
        page=q.page,
        total=len(rows),
        size=q.size,
    )


async def credit_items(store, actor, case_id, q):
    def review(case, materials, previous):
        current(case["revision"] == q.revision)
        result = reviewed_case_result(case, materials, previous)
        return dict(evidence=[], modules={"page": page_for(result, q)})

    return (await store.read(actor, case_id, review))["modules"]["page"]
