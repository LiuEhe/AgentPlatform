from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from ..schemas import day, fmt, key, money


def continuous_coverage(accounts, transactions, start, end):
    spans = defaultdict(set)
    for row in transactions:
        if not row.get("excluded") and row.get("start") and row.get("end"):
            spans[row["account_id"]].add((row["start"], row["end"]))
    for account in accounts:
        cursor = date.fromisoformat(start)
        for first, last in sorted(spans[account["id"]]):
            if (date.fromisoformat(first) - cursor).days > 1:
                break
            cursor = max(cursor, date.fromisoformat(last))
        if cursor.isoformat() < end or account["warnings"]:
            return False
    return bool(accounts)


def check(finance, flow, report, data, actions):
    """Only bridge an interval if the statement coverage and principal movements are known."""
    scope = finance.get("report_scope") or ""
    f = finance.get("scopes", {}).get(scope, {})
    period = next(iter(f.get("periods", [])), "")
    target = day(period + "-12-31" if len(period) == 4 else period)
    source = report["as_of"]
    result = dict(
        id=key(report["id"], scope, period),
        scope=scope,
        target=target,
        source=source,
        amount=data["metrics"]["balance"],
        changes=[],
        reason="",
        restored=None,
        difference=None,
    )

    def stop(reason):
        result["reason"] = reason
        return result

    if "合并" in scope:
        return stop("集团合并与单一主体不可比")
    if not target or not source:
        return stop("缺少财报日或借款数据截至日")
    cells = {c["label"]: c for c in f.get("cells", []) if c["period"] == period}
    short, long = [money(cells.get(k, {}).get("value", "")) for k in ["短期借款", "长期借款"]]
    if short is None or long is None:
        return stop("缺少同口径短期或长期借款")
    if money(cells.get("一年内到期的非流动负债", {}).get("value", "")):
        return stop("需核实一年内到期部分的本金范围")
    result.update(
        finance=fmt(short + long),
        evidence_ids=[
            eid for k in ("短期借款", "长期借款") for eid in cells[k].get("selected_ids", [])
        ],
    )
    amount = money(result["amount"])
    if (
        amount is None
        or report["multiple_dates"]
        or any(
            "币种" in w or "未核齐" in w or "冲突" in w or "缺少页码" in w or "未读取页" in w
            for w in data["warnings"]
        )
    ):
        return stop("借款范围、明细或日期尚未核齐")
    if source != target:
        start, end = sorted([target, source])
        accounts = [
            a
            for a in flow["summary"].get("accounts", [])
            if a.get("selected") and a["role"] == "corporate"
        ]
        covered = continuous_coverage(accounts, flow["transactions"], start, end)
        selected = {a["id"] for a in accounts}
        delta = Decimal()
        incomplete = False
        payments = data["lists"]["payments"]
        serials = Counter(r["number"] for r in flow["transactions"] if r["account_id"] in selected)
        for row in flow["transactions"]:
            if row["account_id"] not in selected or not start < row["date"] <= end:
                continue
            if row.get("excluded") == "重复流水":
                continue
            if (
                row.get("excluded")
                or row.get("balance_error")
                or row["category"] in ("待分类", "退款冲正")
            ):
                incomplete = True
                continue
            if row["category"] not in ("贷款入账", "融资还款"):
                continue
            value = Decimal(row["amount"])
            if (value > 0) != (row["category"] == "贷款入账") or not value:
                incomplete = True
                continue
            mid = key(report["id"], row["id"], value, row["date"], row["category"])
            edit = actions.get(mid)
            refs = [row["id"]]
            interest = None
            principal = None
            if edit:
                interest = edit.get("interest")
                principal = Decimal(edit["principal"])
            elif (
                value < 0
                and row["number"]
                and not any(marker in row["number"] for marker in ("•", "*", "…"))
                and serials[row["number"]] == 1
            ):
                matches = [
                    x
                    for x in payments
                    if x["serial"] == row["number"]
                    and x["date"] == row["date"]
                    and x["interest"]
                    and sum(Decimal(x[k]) for k in ("principal", "interest", "fee")) == -value
                ]
                if len(matches) == 1:
                    principal = Decimal(matches[0]["principal"])
                    interest = matches[0]["interest"]
                    refs.append(matches[0]["id"])
            if principal is None:
                incomplete = True
            else:
                delta += principal if value > 0 else -principal
            result["changes"].append(
                dict(
                    id=mid,
                    date=row["date"],
                    amount=fmt(value),
                    category=row["category"],
                    principal=fmt(principal),
                    interest=interest,
                    manual=bool(edit),
                    evidence_ids=refs,
                )
            )
        if not covered or flow["summary"].get("warning_count"):
            return stop("区间流水覆盖不足，请核实账户和期间")
        if incomplete or not result["changes"]:
            return stop("待核实借还款、本息拆分或其他变动")
        amount += delta if source < target else -delta
    if amount < 0:
        return stop("本金变动超出余额，需核实")
    result.update(restored=fmt(amount), difference=fmt(short + long - amount))
    return result
