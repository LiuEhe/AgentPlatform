import calendar
from decimal import Decimal

from app.agents.due_diligence.calculations.financial import metric


def financial(data):
    result = []
    for period in data:
        annual = period.isdigit()
        prior = (
            f"{int(period[:4]) - 1}{period[4:]}"
            if period[:4].isdigit()
            else {"本期": "上期", "上期": "上两期"}.get(period, "")
        )
        prev = prior if annual else ""

        def get(key, p=period):
            return data.get(p, {}).get(key)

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
            reason = ""
            if value is None:
                if len(available) != len(items):
                    reason = "缺少有效输入或无可比期间"
                else:
                    reason = "基期或分母非正，无法计算"
            result.append(metric(label, base, formula, unit, available, value, reason))

        revenue, profit, cost, flow = map(
            get, ("营业收入", "净利润", "营业成本", "经营活动产生的现金流量净额")
        )
        calc(
            "毛利率",
            "(营业收入 − 营业成本) ÷ 营业收入 × 100",
            "%",
            lambda r, c: (r - c) * 100 / r if r > 0 else None,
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
                lambda n, d, m=multiple: n * m / d if d > 0 else None,
                get(num),
                get(den),
            )
        calc(
            "速动比率",
            "(流动资产合计 − 存货) ÷ 流动负债合计",
            "倍",
            lambda x, y, z: (x - y) / z if z > 0 else None,
            get("流动资产合计"),
            get("存货"),
            get("流动负债合计"),
        )
        for key in ("营业收入", "净利润"):
            calc(
                key + "增减额",
                "本期 − 上年同期",
                "元",
                lambda x, y: x - y,
                get(key),
                get(key, prior),
            )
            calc(
                key + "增长率",
                "(本年 − 上年) ÷ 上年 × 100，仅基期为正",
                "%",
                lambda x, y: (x - y) * 100 / y if y > 0 else None,
                get(key),
                get(key, prior),
            )
        for label, key in (("ROE", "所有者权益合计"), ("ROA", "资产总计")):
            calc(
                label,
                f"净利润 ÷ 平均{key} × 100",
                "%",
                lambda n, x, y: 200 * n / (x + y) if x + y > 0 else None,
                profit,
                get(key, prev),
                get(key),
            )
        for key in ("流动资产合计", "固定资产", "应收账款", "存货"):
            calc(
                key + "占比",
                key + " ÷ 资产总计 × 100",
                "%",
                lambda n, d: n * 100 / d,
                get(key),
                get("资产总计"),
            )
            calc(
                key + "增减额",
                "本期余额 − 上年同期余额",
                "元",
                lambda n, d: n - d,
                get(key),
                get(key, prior),
            )
        calc(
            "利息保障倍数",
            "（利润总额 + 计入损益的利息支出）÷ 利息支出",
            "倍",
            lambda n, i: (n + i) / i if i > 0 else None,
            get("利润总额"),
            get("利息支出"),
        )
        debt = [
            get(k)
            for k in ("短期借款", "长期借款", "一年内到期的有息负债", "应付债券", "租赁负债")
            if get(k)
        ]
        if debt:
            calc("已识别有息负债", "仅加总已披露计息项目", "元", lambda *args: sum(args), *debt)
        days = 366 if annual and calendar.isleap(int(period)) else 365
        for key, den in (("应收账款", "营业收入"), ("存货", "营业成本")):
            calc(
                key + "周转率",
                f"{den} ÷ 平均{key}",
                "次",
                lambda x, y, z: 2 * z / (x + y) if x + y > 0 else None,
                get(key, prev),
                get(key),
                get(den),
            )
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
