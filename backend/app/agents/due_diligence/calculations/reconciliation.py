"""Cross-check facts only at the same subject and period; never infer credit limits."""

import re
from collections import defaultdict
from decimal import Decimal

from app.agents.due_diligence.calculations.financial import metric


def compare(evidence, metrics, ask):
    values = {(m["period"], m["label"]): m for m in metrics if m["value"] is not None}
    utilities = defaultdict(list)
    for e in evidence:
        kind, label = e["type_id"], e["source_field"]
        if kind in {"M67", "M68"} and label in {"用电量", "用水量"} and e.get("period"):
            m = re.fullmatch(r"(\d+(?:\.\d+)?)(千瓦时|度|吨|立方米)", e["value"])
            if m and re.fullmatch(r"\d{4}年?", e["period"]):
                utilities[e["period"][:4], label, m[2]].append((e, Decimal(m[1])))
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
