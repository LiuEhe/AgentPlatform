"""按有效票据及实际分配取数，避免把付款当成交付。"""

from decimal import Decimal


def invoiced(invoices, start, end):
    rows = [
        r
        for r in invoices
        if not r.get("excluded") and r["direction"] == "销售" and start <= r["date"] <= end
    ]
    return (str(sum(Decimal(r["amount"]) for r in rows)) if rows else None, [r["id"] for r in rows])


def allocated(items, kind, direction):
    rows = [
        r
        for r in items
        if r["direction"] == direction and r["source_kind"] == kind and r["basis"] == "含税"
    ]
    return (
        str(sum(Decimal(r["available"]) - Decimal(r["remaining"]) for r in rows)) if rows else None,
        [r["id"] for r in rows],
    )
