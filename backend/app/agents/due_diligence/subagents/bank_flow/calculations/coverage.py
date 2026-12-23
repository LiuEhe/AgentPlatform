import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from ....calculations.financial import decimal_text as fmt


def days(month):
    return calendar.monthrange(int(month[:4]), int(month[5:]))[1]


def months_before(anchor, count):
    end = date.fromisoformat(anchor).replace(day=1)
    result = []
    for _ in range(count):
        end = (end - timedelta(days=1)).replace(day=1)
        result.append(end.isoformat()[:7])
    return result[::-1]


def order(rows):
    # Equal dates retain printed order unless a unique balance sequence indicates reversal.
    if len(rows) < 2:
        return rows

    def score(seq):
        return sum(
            bool(a["balance"] and b["balance"])
            and Decimal(a["balance"]) + Decimal(b["amount"]) == Decimal(b["balance"])
            for a, b in zip(seq, seq[1:], strict=False)
        )

    if rows[0]["date"] > rows[-1]["date"]:
        rows = rows[::-1]
    reverse = rows[::-1]
    if score(reverse) > score(rows):
        rows = reverse
    return sorted(rows, key=lambda r: (r["date"], r.get("clock", "")))


def coverage(a, rows):
    valid = [r for r in rows if not r.get("excluded")]
    if any(r.get("excluded") not in {None, "重复流水"} for r in rows):
        a["warnings"].append("存在未读取、重复待核或冲突的交易，期间不完整")
    spans = {}
    for r in valid:
        if r.get("start") and r.get("end"):
            spans[r["material_id"]] = (r["start"], r["end"], r.get("opening"), r.get("closing"))
    complete = set()
    openings = {}
    closings = {}
    broken = False
    for start, end, opening, closing in spans.values():
        first = date.fromisoformat(start)
        last = date.fromisoformat(end)
        if (last - first).days > 3660:
            a["warnings"].append("单份账单跨度超过十年，请分期核实")
            continue
        if opening:
            if start in openings and openings[start] != Decimal(opening):
                broken = True
            openings[start] = Decimal(opening)
        if closing:
            if end in closings and closings[end] != Decimal(closing):
                broken = True
            closings[end] = Decimal(closing)
        for month in months_before(
            (last + timedelta(days=1)).isoformat(),
            (last.year - first.year) * 12 + 2 + last.month - first.month,
        ):
            if start <= month + "-01" and month + f"-{days(month):02}" <= end:
                complete.add(month)
    seq = order(valid)
    a.update(
        start=min([r["date"] for r in seq] + [s[0] for s in spans.values()], default=""),
        end=max([r["date"] for r in seq] + [s[1] for s in spans.values()], default=""),
    )
    by_day = defaultdict(list)
    inflows = {}
    for r in seq:
        by_day[r["date"]].append(r)
        value = Decimal(r["amount"])
        if r.get("clock") and r["included"]:
            if value > 0:
                inflows[r["date"], value] = r
            elif (source := inflows.get((r["date"], -value))) and source["clock"] < r["clock"]:
                r["turnaround"] = source["id"]
    observed = {r["date"][:7] for r in valid}
    if not complete or observed - complete:
        a["warnings"].append("缺少完整月起止依据，月均只使用完整月份")
    months = []
    previous = None
    prior_day = None
    trusted = False
    for month in sorted(observed | complete):
        total = Decimal(0)
        group = []
        daily = True
        for n in range(1, days(month) + 1):
            key = month + f"-{n:02}"
            d = date.fromisoformat(key)
            if prior_day is not None and d - prior_day > timedelta(days=1):
                trusted = False
                previous = None
            if key in openings:
                if trusted and previous != openings[key]:
                    broken = True
                previous = openings[key]
                trusted = True
            for r in by_day[key]:
                group.append(r)
                value = Decimal(r["amount"])
                if not r["balance"]:
                    trusted = False
                    previous = None
                    continue
                balance = Decimal(r["balance"])
                if previous is not None and previous + value != balance:
                    r["balance_error"] = True
                    broken = True
                previous = balance
            if key in closings and previous is not None and previous != closings[key]:
                broken = True
            if not trusted:
                daily = False
            else:
                total += previous
            prior_day = d
        if month not in complete:
            trusted = False
        months.append(
            dict(
                account=a["masked"],
                account_id=a["id"],
                period=month,
                income=fmt(sum((max(Decimal(r["amount"]), 0) for r in group), Decimal())),
                expense=fmt(sum((max(-Decimal(r["amount"]), 0) for r in group), Decimal())),
                balance=fmt(previous) if previous is not None else "",
                complete=month in complete,
                balance_days=fmt(total) if daily and month in complete else None,
                evidence_ids=[r["id"] for r in group],
            )
        )
    if broken:
        a["warnings"].append("流水余额不连续，请核实排序及缺失记录")
    if broken or any(
        r.get("excluded") not in {None, "重复流水"}
        or r.get("quality") in {"ocr", "vision", "partial"}
        for r in rows
    ):
        for m in months:
            m.update(complete=False, balance_days=None)
    full = [m for m in months if m["complete"]]
    a["complete_months"] = [m["period"] for m in full]
    a["daily_average"] = daily_average(full)
    if not a["daily_average"]:
        a["warnings"].append("缺少连续流水或期初依据，未计算日均余额")
    return months


def daily_average(months):
    if not months or any(m["balance_days"] is None for m in months):
        return None
    return fmt(
        sum(Decimal(m["balance_days"]) for m in months) / sum(days(m["period"]) for m in months)
    )
