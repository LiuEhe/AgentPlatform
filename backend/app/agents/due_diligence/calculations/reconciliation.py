"""Cross-check facts only at the same subject and period; never infer credit limits."""

import re
from collections import defaultdict
from decimal import Decimal

from app.agents.due_diligence.calculations.financial import metric
from app.agents.due_diligence.credit import MONEY, normalize_name


def compare(evidence, rows, metrics, company, ask):
    values = {(m["period"], m["label"]): m for m in metrics if m["value"] is not None}
    credit = defaultdict(list)
    utilities = defaultdict(list)
    contracts = defaultdict(list)
    dates = {e["material_id"]: e["value"] for e in evidence if e["source_field"] == "报告日期"}
    for e in evidence:
        kind, label = e["type_id"], e["source_field"]
        if kind == "M21" and label == "余额":
            day = dates.get(e["material_id"], "").replace("年", "-").replace("月", "-").rstrip("日")
            match = re.fullmatch(MONEY, e["value"])
            if day and match:
                credit[day].append((e, Decimal(match[1]) * (10000 if match[2] == "万元" else 1)))
        if kind in {"M67", "M68"} and label in {"用电量", "用水量"} and e.get("period"):
            m = re.fullmatch(r"(\d+(?:\.\d+)?)(千瓦时|度|吨|立方米)", e["value"])
            if m and re.fullmatch(r"\d{4}年?", e["period"]):
                utilities[e["period"][:4], label, m[2]].append((e, Decimal(m[1])))
        if kind == "M01" and label in {"甲方", "乙方", "购买方", "销售方"}:
            party = normalize_name(e["value"])
            if party != normalize_name(company):
                contracts[party].append(e["id"])
    for year, label in values:
        if label != "营业收入增长率" or not year.isdigit():
            continue
        current = values.get((year, "应收账款"))
        previous = values.get((str(int(year) - 1), "应收账款"))
        if not current or not previous or Decimal(previous["value"]) <= 0:
            continue
        delta = (
            (Decimal(current["value"]) - Decimal(previous["value"]))
            * 100
            / Decimal(previous["value"])
        )
        growth = metric(
            "应收账款增长率",
            year,
            "(本年末 − 上年末) ÷ 上年末 × 100",
            "%",
            [current, previous],
            delta,
        )
        metrics.append(growth)
        revenue = values[year, label]
        if Decimal(growth["value"]) > Decimal(revenue["value"]):
            ask(
                year + " 应收账款增速高于收入增速",
                "应收账款与收入变化不同步。",
                "请补充账龄及期后回款明细。",
                growth["evidence_ids"] + revenue["evidence_ids"],
            )
    for day, entries in credit.items():
        refs = [e["id"] for e, _ in entries]
        if len(entries) > 1:
            ask(
                "征信余额口径待核对",
                "同一日期存在多项余额，明细与合计可能重复。",
                "请区分账户明细与汇总余额。",
                refs,
            )
            continue
        amount = entries[0][1]
        item = metric(
            "征信报告余额",
            day,
            "原始余额换算为元",
            "元",
            [dict(label="余额", period=day, value=str(amount), unit="元", evidence_ids=refs)],
            amount,
        )
        metrics.append(item)
        year = day[:4]
        short, long = values.get((year, "短期借款")), values.get((year, "长期借款"))
        if not day.endswith("-12-31") or not short or not long:
            ask(
                "借款与征信余额待核实",
                "缺少同一时点的短期、长期借款及征信余额。",
                "请核对查询日期与负债范围。",
                refs,
            )
        else:
            diff = Decimal(short["value"]) + Decimal(long["value"]) - amount
            check = metric(
                "借款与征信余额差额",
                year,
                "短期借款 + 长期借款 − 年末征信余额",
                "元",
                [short, long, item],
                diff,
            )
            metrics.append(check)
            if diff:
                ask(
                    "年末借款余额差异",
                    check["value"] + "元",
                    "请核实授信机构、借款范围及未入账项目。",
                    check["evidence_ids"],
                )
    for (year, label, unit), entries in utilities.items():
        prev = utilities.get((str(int(year) - 1), label, unit), [])
        growth = values.get((year, "营业收入增长率"))
        if len(entries) == len(prev) == 1 and growth and prev[0][1] > 0:
            change = (entries[0][1] - prev[0][1]) * 100 / prev[0][1]
            inputs = [
                dict(
                    label=label,
                    period=e["period"],
                    unit=unit,
                    value=str(value),
                    evidence_ids=[e["id"]],
                )
                for e, value in entries + prev
            ]
            m = metric(
                label + "增长率",
                year,
                "(本年用量 − 上年用量) ÷ 上年用量 × 100",
                "%",
                inputs,
                change,
            )
            metrics.append(m)
            if Decimal(growth["value"]) * change < 0:
                ask(
                    year + " 收入与" + label + "变化方向不一致",
                    "经营规模与能耗变化方向相反。",
                    "请核实经营地点、代缴及生产方式变化。",
                    growth["evidence_ids"] + m["evidence_ids"],
                )
    parties = {
        k: {
            normalize_name(r["other"])
            for r in group
            if not r.get("excluded") and r["other"] and (k != "transactions" or r["included"])
        }
        for k, group in rows.items()
    }
    for name, refs in contracts.items():
        if name not in parties["transactions"] or name not in parties["invoices"]:
            ask(
                "合同履约待核实",
                name + " 未同时匹配开票及收付款对手方。",
                "请核对合同执行、代收代付与发票明细。",
                refs,
            )
