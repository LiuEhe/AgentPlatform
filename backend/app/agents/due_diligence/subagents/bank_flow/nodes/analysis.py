from collections import defaultdict
from datetime import date
from decimal import Decimal

from ....calculations.financial import decimal_text as fmt
from ..calculations.coverage import coverage, months_before
from ..calculations.reconcile import accounts_for, apply_reviews, deduplicate, redact
from ..calculations.report import project, share
from ..schemas import TYPE, stable


def inputs(result, materials, previous):
    return dict(
        company=result["subject_key"],
        evidence=[e for e in result["evidence"] if e["type_id"] == TYPE and e.get("detail")],
        materials=[m for m in materials if m.get("type_id") == TYPE and m["included"]],
        decision=previous.get("bank_decisions", {}).get(result["subject_key"], {}),
        anchor=previous.get("bank_anchor") or date.today().isoformat(),
    )


def reconcile(company, evidence, materials, decision, anchor):
    accounts, rows = accounts_for(evidence, company, decision)
    warnings = []
    counts = defaultdict(int)
    for r in rows:
        counts[r["material_id"]] += 1
    for m in materials:
        if not counts[str(m["id"])] or m.get("error"):
            warnings.append(m["file_name"] + " 未完整识别，请核实或重试")
        for b in m.get("blocks", []):
            if b.get("quality") == "partial":
                warnings.append(m["file_name"] + " · " + b["locator"] + " 缺少可核对文字")
            warnings.extend(m["file_name"] + " · " + err for err in b.get("bank_errors", []))
    if set(decision.get("account_ids", [])) - accounts.keys():
        warnings.append("已选账户发生变化，请重新核实账户范围")
    deduplicate(rows)
    apply_reviews(accounts, rows, decision)
    redact(rows)
    return dict(accounts=accounts, rows=rows, warnings=warnings, anchor=anchor, decision=decision)


def totals(rows):
    raw_in = raw_out = income = expense = Decimal(0)
    pending = 0
    for r in rows:
        if r.get("excluded"):
            continue
        amount = Decimal(r["amount"])
        raw_in += max(amount, 0)
        raw_out += max(-amount, 0)
        if r["review_state"] == "pending":
            pending += 1
        if r["included"]:
            effective = Decimal(r["effective"])
            income += max(effective, 0)
            expense += max(-effective, 0)
    return dict(
        raw_in=fmt(raw_in),
        raw_out=fmt(raw_out),
        income=fmt(income),
        expense=fmt(expense),
        net=fmt(income - expense),
        pending=pending,
        count=len(rows),
    )


def summarize(accounts, rows, warnings, anchor, decision):
    by_account = defaultdict(list)
    by_month = defaultdict(list)
    parties = defaultdict(Decimal)
    selected = []
    risks = []
    for row in rows:
        aid = row["account_id"]
        by_account[aid].append(row)
        if accounts[aid]["selected"]:
            selected.append(row)
            by_month[row["date"][:7]].append(row)
            if row["included"]:
                amount = Decimal(row["effective"])
                parties["收入" if amount > 0 else "支出", row["other"]] += abs(amount)
    monthly = []
    for aid, a in accounts.items():
        group = by_account[aid]
        periods = coverage(a, group)
        monthly.extend(periods)
        full = [m for m in periods if m["complete"]]
        a.update(**totals(group))
        for label, key in (("avg_in", "income"), ("avg_out", "expense")):
            a[label] = fmt(sum(Decimal(m[key]) for m in full) / len(full)) if full else None
        a["blocked"] = sum(bool(r.get("excluded")) for r in group)
    for r in rows:
        issue = r.get("excluded") or (
            "余额断点"
            if r.get("balance_error")
            else r["reason"]
            if r["review_state"] == "pending"
            else ""
        )
        if r.get("turnaround"):
            issue = "当日先收后付同额，请核实交易背景"
        if issue:
            risks.append(
                dict(
                    id=r["id"],
                    account_id=r["account_id"],
                    message=issue,
                    source=r["file_name"] + " · " + r["locator"],
                )
            )
    summary = totals(selected)
    leaders = []
    for direction, key in (("收入", "income"), ("支出", "expense")):
        ranked = sorted(
            ((other, amount) for (d, other), amount in parties.items() if d == direction and other),
            key=lambda pair: -pair[1],
        )
        total = Decimal(summary[key])
        leaders.append(
            dict(
                direction=direction,
                unknown=fmt(parties.get((direction, ""), Decimal())),
                top_share=share(sum(x[1] for x in ranked[:5]), total),
                rows=[
                    dict(other=other, amount=fmt(value), share=share(value, total))
                    for other, value in ranked[:20]
                ],
            )
        )
    public = sum(
        Decimal(a["income"])
        for a in accounts.values()
        if a["selected"] and a["role"] == "corporate"
    )
    slots = project(accounts, monthly, rows, anchor, decision, warnings)
    version = stable(
        [
            decision.get("flow_basis"),
            [(a["id"], a["own"]) for a in accounts.values() if a["selected"]],
            [
                (r["id"], r["review_state"], r["category"], r.get("effective"), r["linked_ids"])
                for r in selected
            ],
            slots,
        ]
    )
    stale = [key for key, edit in decision.get("manual", {}).items() if edit["version"] != version]
    for m in monthly:
        if accounts[m["account_id"]]["selected"]:
            by_month.setdefault(m["period"], [])
    summary.update(
        accounts=list(accounts.values()),
        monthly=[
            dict(period=p, **totals(group)) for p, group in sorted(by_month.items(), reverse=True)
        ],
        warnings=warnings[:40],
        warning_count=len(warnings),
        risks=risks[:30],
        risk_count=len(risks),
        leaders=leaders,
        corporate_share=share(public, Decimal(summary["income"])),
        flow_basis=decision.get("flow_basis"),
        report=slots,
        anchor=anchor,
        window=months_before(anchor, 6),
        version=version,
        stale=stale,
    )
    return dict(
        summary=summary,
        transactions=rows,
        monthly=[m for m in monthly if accounts[m["account_id"]]["selected"]],
    )


def calculate(**sources):
    return summarize(**reconcile(**sources))
