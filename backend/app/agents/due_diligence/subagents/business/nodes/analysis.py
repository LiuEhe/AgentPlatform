from collections import defaultdict
from decimal import Decimal

from ....credit import normalize_name as norm
from ..calculations import register
from ..calculations.allocation import allocate, sources
from ..schemas import TYPES, fmt, signature


def inputs(result, materials, previous, flow):
    transactions = [r for r in flow["transactions"] if r["included"]] if flow else []
    valid_ids = {r["id"] for r in transactions}
    accounts = (
        [dict(id=a["id"], role=a["role"]) for a in flow["summary"]["accounts"] if a["selected"]]
        if flow
        else []
    )
    return dict(
        company=result["subject_key"],
        materials=[m for m in materials if m["included"] and m.get("type_id") in TYPES],
        evidence=[e for e in result["evidence"] if e["type_id"] in TYPES],
        memos={
            e["id"]: e["detail"]["memo"]
            for e in result["evidence"]
            if e["id"] in valid_ids and e["type_id"] == "M11" and e.get("detail")
        },
        decisions=previous.get("business_decisions", {}).get(result["subject_key"], {}),
        flow=dict(transactions=transactions, summary=dict(accounts=accounts)),
    )


def collect(company, materials, evidence, memos, decisions, flow):
    contracts = register.contracts(evidence, company)
    invoices = register.invoices(evidence, company)
    warnings = []
    recognized = {e["material_id"] for e in evidence if e.get("contract") or e.get("detail")}
    for m in materials:
        if str(m["id"]) not in recognized:
            warnings.append(m["file_name"] + " 缺少可核实的合同或逐票明细")
        for block in m.get("blocks", []):
            warnings.extend(
                m["file_name"] + " · " + err for err in block.get("business_errors", [])
            )
    items = list(sources(invoices, flow, memos))
    return dict(
        contracts=contracts, invoices=invoices, items=items, decisions=decisions, warnings=warnings
    )


def check(c):
    issues = []
    if c["issue"]:
        issues.append(c["issue"])
    if not c["total"]:
        issues.append("合同总额未确定")
    if c["basis"] == "待核实":
        issues.append("缺少合同含税约定")
    gross = c["basis"] == "含税"
    invoice_bases = {a["basis"] for a in c["links"] if a["source_kind"] == "invoice"}
    if len(invoice_bases) > 1:
        c["invoiced"] = None
        issues.append("已关联发票含税口径不同，不合计")
    for source, key, label in (("invoice", "invoiced", "开票"), ("transaction", "paid", "结算")):
        linked = [a for a in c["links"] if a["source_kind"] == source]
        rate = None
        if not linked:
            issues.append("缺少已核实" + label + "记录")
        elif c["total"] and all(a["basis"] == c["basis"] for a in linked):
            rate = fmt(Decimal(c[key]) * 100 / Decimal(c["total"]))
            if Decimal(c[key]) > Decimal(c["total"]):
                issues.append(label + "超过合同总额，请核对预付款、变更或重复")
        elif source == "transaction" and not gross:
            issues.append("付款与合同含税口径尚未对齐")
        c[key + "_pct"] = rate
    c["difference"] = (
        fmt(Decimal(c["invoiced"]) - Decimal(c["paid"]))
        if gross and Decimal(c["invoiced"]) and Decimal(c["paid"])
        else None
    )
    if c["difference"] not in {None, "0.00"}:
        issues.append("票款存在差异，请核实结算节点及退款")
    c["warnings"] = issues
    c["fulfilment"] = (
        "履约条件待核实" if c.get("terms") or c.get("due") else "缺少付款节点及交付依据"
    )


def rankings(contracts, items, basis, year):
    parties = defaultdict(list)
    for row in contracts if basis == "contract" else items:
        if basis == "contract":
            when = row.get("signed", "")
            if row["issue"] or not row["total"] or row["basis"] != "含税":
                continue
            amount = row["total"]
        else:
            if row["source_kind"] != basis:
                continue
            when = row["date"]
            amount = row["amount"] if basis == "invoice" else row["available"]
        if year and when[:4] != year or not row["other"]:
            continue
        parties[row["direction"], row.get("other_id") or norm(row["other"])].append(
            (row, when[:7], amount)
        )
    out = []
    for (direction, _), rows in parties.items():
        out.append(
            dict(
                direction=direction,
                other=rows[0][0]["other"],
                months=sorted({m for _, m, _ in rows if m}),
                amount=fmt(sum(Decimal(v) for _, _, v in rows)),
                products=sorted({r["product"] for r, _, _ in rows if r.get("product")})[:10],
            )
        )
    return {
        d: sorted((r for r in out if r["direction"] == d), key=lambda r: -Decimal(r["amount"]))[:5]
        for d in ("销售", "采购")
    }


def summarize(contracts, invoices, items, decisions, warnings):
    stale = allocate(contracts, items, decisions)
    for c in contracts:
        check(c)
    for i in invoices:
        if i.get("excluded") and not i["excluded"].startswith("已冲减"):
            warnings.append(i["number"] + " · " + i["excluded"])
    basis = decisions.get("basis", "invoice")
    year = decisions.get("year", "")
    leaders = rankings(contracts, items, basis, year)
    years = sorted(
        {d[:4] for d in [*(r.get("signed") for r in contracts), *(s["date"] for s in items)] if d},
        reverse=True,
    )
    products = sorted(
        {
            x["product"]
            for x in [*contracts, *invoices]
            if x.get("product")
            and x["direction"] == "销售"
            and not x.get("issue")
            and not x.get("excluded")
        }
    )
    totals = {}
    for kind in ("invoice", "transaction"):
        for direction in ("销售", "采购"):
            group = [s for s in items if s["source_kind"] == kind and s["direction"] == direction]
            for key in ("available", "remaining"):
                totals[kind + direction + key] = fmt(
                    sum(Decimal(s[key]) for s in group if s["basis"] == "含税")
                )
    version = signature(
        [(c["id"], c["links"], c["warnings"]) for c in contracts],
        [(s["version"], s["remaining"]) for s in items],
        warnings,
        basis,
        year,
        leaders,
    )
    summary = dict(
        version=version,
        basis=basis,
        year=year,
        years=years,
        leaders=leaders,
        products=products[:12],
        totals=totals,
        contract_count=len(contracts),
        invoice_count=len(invoices),
        source_count=len(items),
        unassigned=sum(Decimal(s["remaining"]) > 0 for s in items),
        net_only=sum(s["basis"] == "不含税" for s in items),
        matched=sum(c["difference"] is not None for c in contracts),
        invalid=len(stale),
        warnings=warnings[:40],
        warning_count=len(warnings),
        stale=[],
    )
    return dict(summary=summary, contracts=contracts, invoices=invoices, items=items, invalid=stale)


def show_allocated(flow, business):
    amounts = {
        s["id"]: fmt(Decimal(s["available"]) - Decimal(s["remaining"]))
        for s in business["items"]
        if s["source_kind"] == "transaction"
    }
    for row in flow["transactions"]:
        if row["id"] in amounts:
            row["allocated"] = amounts[row["id"]]


def calculate(**kwargs):
    return summarize(**collect(**kwargs))
