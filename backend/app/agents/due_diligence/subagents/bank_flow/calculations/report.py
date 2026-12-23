"""Template3 separates the six-month sales check from twelve-month availability."""

from collections import defaultdict
from decimal import Decimal

from ....calculations.financial import decimal_text as fmt
from .coverage import days, months_before
from .reconcile import bucket

RELATED_NOTES = {
    "对销售收入真实性的调查和判断",
    "经营情况总体分析及评价（应有明确的结论）",
    "第一还款来源评价",
    "需求合理性分析",
    "其他核实方式",
}
BANKS = {"工行公账": "1", "农行公账": "2", "我行公账": "", "其他": ""}
BASIS = {"receipts": "经营净回款", "inflow": "原始流入", "both": "原始收付合计"}
SLOTS = {"is_已提供银行流水", "流水时间", "流量", "收入走公司账户比例", "我行账户结算比例"}


def slot(name, label):
    suffix = "5" if name == "其他" and label == "平均余额" else BANKS[name]
    return "主要结算情况" + name + label + suffix


SLOTS.update(slot(n, k) for n in BANKS for k in ("月流入", "月流出", "平均余额", "备注"))


def share(part, total):
    return fmt(part * 100 / total) if total > 0 else None


def project(accounts, monthly, rows, anchor, decision, warnings):
    chosen = {k: v for k, v in accounts.items() if v["selected"]}
    months = months_before(anchor, 12)
    recent = months[-6:]
    values = {}
    if not chosen or warnings:
        return values
    if all(set(months) <= set(a["complete_months"]) for a in chosen.values()):
        values["is_已提供银行流水"] = "1"
    groups = defaultdict(list)
    for a in chosen.values():
        if a["role"] == "corporate":
            bank = "我行公账" if a["own"] else bucket(a["bank"])
            if bank:
                groups[bank].append(a)
    for name, group in groups.items():
        common = set.intersection(*(set(a["complete_months"]) for a in group)) & set(months)
        if not common:
            continue
        ids = {a["id"] for a in group}
        entries = [m for m in monthly if m["account_id"] in ids and m["period"] in common]
        for label, key in (("月流入", "income"), ("月流出", "expense")):
            value = sum(Decimal(m[key]) for m in entries) / len(common)
            values[slot(name, label)] = fmt(value) + "元"
        if all(m["balance_days"] is not None for m in entries):
            total = sum(Decimal(m["balance_days"]) for m in entries)
            values[slot(name, "平均余额")] = fmt(total / sum(days(m) for m in common)) + "元"
        values[slot(name, "备注")] = "完整月份 " + "、".join(sorted(common))
    if not all(set(recent) <= set(a["complete_months"]) for a in chosen.values()):
        return values
    window = [
        r
        for r in rows
        if r["account_id"] in chosen and not r.get("excluded") and r["date"][:7] in recent
    ]
    reviewed = not any(r["review_state"] == "pending" for r in window)
    sales = [r for r in window if r["included"] and Decimal(r["effective"]) > 0]
    total = sum((Decimal(r["effective"]) for r in sales), Decimal())
    if reviewed and total:
        for key, ids in (
            ("收入走公司账户比例", {k for k, v in chosen.items() if v["role"] == "corporate"}),
            ("我行账户结算比例", {k for k, v in chosen.items() if v["own"]}),
        ):
            if key == "我行账户结算比例" and not ids:
                continue
            part = sum(Decimal(r["effective"]) for r in sales if r["account_id"] in ids)
            values[key] = share(part, total) + "%"
    basis = decision.get("flow_basis")
    if basis and reviewed:
        if basis == "receipts":
            amount = total
        elif any(a["role"] == "personal" for a in chosen.values()):
            return values
        else:
            amount = sum(
                (
                    abs(Decimal(r["amount"]))
                    for r in window
                    if basis == "both" or Decimal(r["amount"]) > 0
                ),
                Decimal(),
            )
        values["流水时间"] = recent[0] + " 至 " + recent[-1]
        values["流量"] = fmt(amount) + "元（" + BASIS[basis] + "）"
    return values
