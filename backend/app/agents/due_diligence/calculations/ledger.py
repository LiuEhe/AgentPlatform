"""全量逐行复算，汇总仅代表已提供的明细。"""

import re
from collections import defaultdict
from decimal import Decimal

from app.agents.due_diligence.calculations.financial import decimal_text, metric

CATEGORIES = ("经营回款", "经营支出", "内部互转", "贷款入账", "退款冲正", "关联往来", "待分类")


def classify(row):
    amount = Decimal(row["amount"])
    for rule, category in (
        ("退款|红冲|冲正|退货", "退款冲正"),
        ("股东|关联方", "关联往来"),
        ("贷款发放|贷款入账|借款入账", "贷款入账" if amount > 0 else "待分类"),
        ("销售回款|货款|服务费|采购款", "经营回款" if amount > 0 else "经营支出"),
    ):
        if re.search(rule, row["memo"]):
            return category
    return "待分类"


def ledger(evidence, edits):
    details = {"transactions": [], "invoices": []}
    warnings = []
    seen = {}
    matches = defaultdict(list)
    for e in evidence:
        if not e.get("detail"):
            continue
        item = dict(
            e["detail"],
            id=e["id"],
            locator=e["locator"],
            file_name=e["file_name"],
            material_id=e["material_id"],
        )
        bank = e["type_id"] == "M11"
        rows = details["transactions" if bank else "invoices"]
        if bank:
            item["category"] = classify(item)
            key = (
                "bank",
                item["account"],
                item["number"]
                or tuple(item[k] for k in ("date", "amount", "balance", "other", "memo")),
            )
        else:
            key = ("invoice", item["seller"], item["number"])
        rows.append(item)
        if e.get("incomplete"):
            item["excluded"] = "明细存在未读取行"
            warnings.append(("明细不完整，未参与合计", e["id"]))
            continue
        if key in seen:
            item["excluded"] = "疑似重复"
            if any(
                item.get(k) != seen[key].get(k)
                for k in ("amount", "date", "other", "tax", "balance")
            ):
                seen[key]["excluded"] = item["excluded"] = "重复编号存在冲突"
            warnings.append((item["excluded"] + "，请核对原件", e["id"]))
            continue
        seen[key] = item
        if bank and item["other_account"]:
            matches[
                item["account"], item["other_account"], item["date"], Decimal(item["amount"])
            ].append(item)
    refunds = defaultdict(list)
    for row in details["transactions"]:
        if not row.get("excluded") and row["other"] and row["category"] in {"经营回款", "经营支出"}:
            refunds[row["account"], row["other"], Decimal(row["amount"])].append(row)
    for row in details["transactions"]:
        if row["category"] == "退款冲正" and not row.get("excluded"):
            related = [
                r
                for r in refunds.get((row["account"], row["other"], -Decimal(row["amount"])), [])
                if r["date"] <= row["date"] and "linked_id" not in r
            ]
            if len(related) == 1:
                original = related[0]
                row["linked_id"] = original["id"]
                original["linked_id"] = row["id"]
                original["category"] = "退款冲正"
            else:
                warnings.append(("退款冲正无法唯一匹配原交易，请核对净回款", row["id"]))
    for (account, other, day, amount), items in matches.items():
        reverse = matches.get((other, account, day, -amount), [])
        if len(items) == len(reverse) == 1 and account != other:
            items[0]["category"] = "内部互转"
            items[0]["linked_id"] = reverse[0]["id"]
    totals = defaultdict(list)
    accounts = defaultdict(list)
    parties = defaultdict(list)
    for kind, rows in details.items():
        for row in rows:
            if row.get("excluded"):
                continue
            month = row["date"][:7]
            if kind == "transactions":
                if row["id"] in edits:
                    row["category"] = edits[row["id"]]
                    row["manual"] = True
                accounts[row["account"]].append(row)
                label = row["category"]
                if label == "待分类":
                    warnings.append(("请核对未分类收支，仅已识别的经营回款计入收入对照", row["id"]))
                if label == "内部互转":
                    continue
                if label in {"经营回款", "经营支出", "贷款入账"}:
                    label += "金额"
                label = (
                    label
                    if label.endswith("金额")
                    else label + ("流入" if Decimal(row["amount"]) > 0 else "流出")
                )
            else:
                label = row["category"] + "开票不含税金额"
            for period in (month, month[:4]):
                totals[period, label].append(row)
            if row["other"]:
                parties[month[:4], label, row["other"]].append(row)
    monthly = []
    for account, rows in accounts.items():
        if rows[0]["date"] > rows[-1]["date"]:
            rows.reverse()
        groups = defaultdict(list)
        previous = None
        for row in rows:
            value = Decimal(row["amount"])
            if (
                row["balance"]
                and previous is not None
                and previous + value != Decimal(row["balance"])
            ):
                warnings.append(("流水余额不连续，请核实排序及缺失记录", row["id"]))
            previous = Decimal(row["balance"]) if row["balance"] else None
            groups[row["date"][:7]].append(row)
        for month, group in groups.items():
            monthly.append(
                dict(
                    account=account,
                    period=month,
                    income=decimal_text(
                        sum(
                            (Decimal(r["amount"]) for r in group if Decimal(r["amount"]) > 0),
                            Decimal(),
                        )
                    ),
                    expense=decimal_text(
                        sum(
                            (-Decimal(r["amount"]) for r in group if Decimal(r["amount"]) < 0),
                            Decimal(),
                        )
                    ),
                    balance=group[-1]["balance"],
                    evidence_ids=[r["id"] for r in group],
                )
            )
    indicators = []
    sums = {}
    for (period, label), group in sorted(totals.items(), reverse=True):
        value = sum(Decimal(r["amount"]) for r in group)
        sums[period, label] = value
        if label.endswith("流出") or label == "经营支出金额":
            value = -value
        indicators.append(
            metric(
                label,
                period,
                "所提供明细按日期及类别去重汇总",
                "元",
                [
                    dict(
                        label=label,
                        period=period,
                        value=str(value),
                        unit="元",
                        evidence_ids=[r["id"] for r in group],
                    )
                ],
                value,
            )
        )
    top = []
    for (year, label, other), rows in parties.items():
        total = sums[year, label]
        amount = sum(Decimal(r["amount"]) for r in rows)
        top.append(
            dict(
                period=year,
                label=label,
                other=other,
                amount=decimal_text(amount),
                share=decimal_text(amount * 100 / total) if total else None,
                evidence_ids=[r["id"] for r in rows],
            )
        )
    top.sort(key=lambda r: abs(Decimal(r["amount"])), reverse=True)
    return details, indicators, monthly, top[:20], warnings
