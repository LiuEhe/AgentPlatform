"""All inputs are material evidence. No model or storage dependency."""

import calendar
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.agents.due_diligence.credit import FINANCIAL, MONEY


def decimal_text(value):
    with localcontext() as ctx:
        ctx.prec = 48
        return format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def metric(label, period, formula, unit, inputs, value=None, reason=""):
    return dict(
        label=label,
        period=period,
        formula=formula,
        unit=unit,
        value=decimal_text(value) if value is not None else None,
        reason=reason or ("缺少科目、期间不可比或分母为零" if value is None else ""),
        evidence_ids=list(dict.fromkeys(i for x in inputs for i in x["evidence_ids"])),
        inputs=[{k: x[k] for k in ("label", "period", "value", "unit")} for x in inputs],
    )


def financial(evidence, fields, invalid):
    data = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    scopes = defaultdict(set)
    confirmed = {
        i for field in fields.values() if field.get("confirmed") for i in field["evidence_ids"]
    }
    for e in evidence:
        key = e.get("field_key")
        if key not in FINANCIAL or not e.get("period") or e["material_id"] in invalid:
            continue
        period = e["period"].removesuffix("年")
        if m := re.fullmatch(r"(\d{4})年(\d+)月", period):
            period = f"{m[1]}-{int(m[2]):02}"
        match = re.fullmatch(MONEY, e["value"])
        if match:
            amount = Decimal(match[1]) * (10000 if match[2] == "万元" else 1)
            data[period][key][amount].append(e["id"])
            scopes[period].add(e.get("scope", "未标明"))
    result = []
    for period in sorted(data, reverse=True):
        annual = period.isdigit()
        prior = (
            f"{int(period[:4]) - 1}{period[4:]}"
            if period[:4].isdigit()
            else {"本期": "上期", "上期": "上两期"}.get(period, "")
        )
        prev = prior if annual else ""

        def get(key, p=period, base=period):
            if len(scopes[p]) != 1 or scopes[p] != scopes[base]:
                return None
            values = data[p].get(key, {})
            if len(values) != 1:
                values = {
                    value: ids for value, ids in values.items() if confirmed.intersection(ids)
                }
            if len(values) != 1:
                return None
            value, ids = next(iter(values.items()))
            return dict(label=key, period=p, unit="元", value=str(value), evidence_ids=ids)

        for key in sorted(data[period]):
            item = get(key)
            if item:
                result.append(
                    metric(key, period, "原件金额统一为元", "元", [item], Decimal(item["value"]))
                )
            else:
                result.append(
                    metric(key, period, "原件金额统一为元", "元", [], reason="口径或金额冲突")
                )

        def calc(label, formula, unit, fn, *items, base=period):
            available = [item for item in items if item]
            value = None
            if len(available) == len(items):
                try:
                    value = fn(*(Decimal(item["value"]) for item in items))
                except ArithmeticError:
                    pass
            result.append(metric(label, base, formula, unit, available, value))

        revenue, profit, cost, flow = map(
            get, ("营业收入", "净利润", "营业成本", "经营活动产生的现金流量净额")
        )
        calc(
            "毛利率",
            "(营业收入 − 营业成本) ÷ 营业收入 × 100",
            "%",
            lambda r, c: (r - c) * 100 / r,
            revenue,
            cost,
        )
        for label, num, den, multiple in (
            ("净利率", "净利润", "营业收入", 100),
            ("资产负债率", "负债合计", "资产总计", 100),
            ("流动比率", "流动资产合计", "流动负债合计", 1),
            ("经营现金净流量与净利润比", "经营活动产生的现金流量净额", "净利润", 1),
        ):
            calc(
                label,
                f"{num} ÷ {den}" + (" × 100" if multiple == 100 else ""),
                "%" if multiple == 100 else "倍",
                lambda n, d, m=multiple: n * m / d,
                get(num),
                get(den),
            )
        calc(
            "速动比率",
            "(流动资产合计 − 存货) ÷ 流动负债合计",
            "倍",
            lambda x, y, z: (x - y) / z,
            get("流动资产合计"),
            get("存货"),
            get("流动负债合计"),
        )
        for key in ("营业收入", "净利润"):
            calc(
                key + "增长率",
                "(本年 − 上年) ÷ 上年 × 100，仅基期为正",
                "%",
                lambda x, y: (x - y) * 100 / y if y > 0 else None,
                get(key),
                get(key, prior),
            )
        days = 366 if annual and calendar.isleap(int(period)) else 365
        for key, den in (("应收账款", "营业收入"), ("存货", "营业成本")):
            calc(
                key + "周转天数",
                f"(上年末 + 本年末) ÷ 2 × {days} ÷ {den}",
                "天",
                lambda x, y, z, d=days: (x + y) * d / 2 / z if z > 0 else None,
                get(key, prev),
                get(key),
                get(den),
            )
    return result
