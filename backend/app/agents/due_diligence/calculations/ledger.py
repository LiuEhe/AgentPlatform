"""全量逐行复算，汇总仅代表已提供的明细。"""

from collections import defaultdict
from decimal import Decimal

from app.agents.due_diligence.calculations.financial import decimal_text, metric


def ledger(evidence, flow):
    details = {"transactions": flow["transactions"], "invoices": []}
    warnings = []
    seen = {}
    for e in evidence:
        if not e.get("detail") or e["type_id"] not in {"M18", "M69"}:
            continue
        item = dict(
            e["detail"],
            id=e["id"],
            locator=e["locator"],
            file_name=e["file_name"],
            material_id=e["material_id"],
        )
        details["invoices"].append(item)
        key = (item["seller"], item["number"])
        if e.get("incomplete"):
            item["excluded"] = "明细存在未读取行"
            warnings.append(("明细不完整，未参与合计", e["id"]))
        elif key in seen:
            item["excluded"] = "疑似重复"
            if any(
                item.get(k) != seen[key].get(k)
                for k in ("amount", "date", "other", "tax", "balance")
            ):
                seen[key]["excluded"] = item["excluded"] = "重复编号存在冲突"
            warnings.append((item["excluded"] + "，请核对原件", e["id"]))
        else:
            seen[key] = item
    totals = defaultdict(list)
    parties = defaultdict(list)
    for kind, rows in details.items():
        for row in rows:
            if row.get("excluded"):
                continue
            if kind == "transactions":
                if row.get("balance_error"):
                    warnings.append(("流水余额不连续，请核实排序及缺失记录", row["id"]))
                if row["review_state"] == "pending":
                    warnings.append(("待核实交易未计入经营收支", row["id"]))
                if not row["included"]:
                    continue
                label = row["category"] + "金额"
                row = dict(row, amount=row["effective"])
            else:
                label = row["category"] + "开票不含税金额"
            month = row["date"][:7]
            for period in (month, month[:4]):
                totals[period, label].append(row)
            if row["other"]:
                parties[month[:4], label, row["other"]].append(row)
    monthly = flow["monthly"]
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
                        evidence_ids=[
                            eid for r in group for eid in [r["id"], *r.get("linked_ids", [])]
                        ],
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
