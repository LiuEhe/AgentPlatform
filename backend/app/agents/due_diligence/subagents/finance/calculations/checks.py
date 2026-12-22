from decimal import Decimal

from ..schemas import STATEMENTS
from .inputs import yuan


def checks(periods, cells, data, sources, metrics):
    risks = []
    missing = []

    def warn(period, message, keys, refs=None, difference=None):
        inputs = [data[period][k] for k in keys if data[period].get(k)]
        related = [
            m["label"]
            for m in metrics
            if m["period"] == period and any(x["label"] in keys for x in m["inputs"])
        ]
        risks.append(
            dict(
                period=period,
                message=message,
                labels=list(keys),
                severity="警告",
                difference=str(difference) if difference is not None else None,
                affected=related,
                action="请核对原件、期间和采用值，补充差异说明。",
                evidence_ids=refs or [eid for x in inputs for eid in x["evidence_ids"]],
            )
        )

    for c in cells:
        values = {yuan(sources[eid]["value"]) for eid in c["evidence_ids"]}
        if len(values) > 1:
            diff = max(values) - min(values)
            c["alternatives"] = list(dict.fromkeys(sources[i]["value"] for i in c["evidence_ids"]))
            warn(
                c["period"],
                f"{c['label']}来源相差 {diff / 10000:f} 万元，取值状态为{c['origin']}",
                [c["label"]],
                c["evidence_ids"],
                diff,
            )
    for p in periods:
        values = {k: Decimal(x["value"]) for k, x in data[p].items() if x}
        for title, labels in STATEMENTS.items():
            if not any(
                k in values
                and any(
                    sources.get(i, {}).get("type_id") != "M15" for i in data[p][k]["evidence_ids"]
                )
                for k in labels
            ):
                missing.append(f"{p} {title}")

        def balance(message, positive, negative, values=values, p=p):
            keys = positive + negative
            if all(k in values for k in keys):
                diff = sum(values[k] for k in positive) - sum(values[k] for k in negative)
                if abs(diff) > Decimal("0.01"):
                    warn(p, f"{message}相差 {abs(diff) / 10000:f} 万元", keys, difference=diff)

        balance("资产与负债及权益", ["资产总计"], ["负债合计", "所有者权益合计"])
        balance("资产负债表两侧总额", ["资产总计"], ["负债和所有者权益合计"])
        balance("净利润与税后利润", ["利润总额"], ["所得税费用", "净利润"])
        balance(
            "现金净增加额与各项现金流",
            ["现金及现金等价物净增加额"],
            [
                "经营活动产生的现金流量净额",
                "投资活动产生的现金流量净额",
                "筹资活动产生的现金流量净额",
                "汇率变动对现金及现金等价物的影响",
            ],
        )
        balance(
            "现金期末余额与期初加净增加额",
            ["期末现金及现金等价物余额"],
            ["期初现金及现金等价物余额", "现金及现金等价物净增加额"],
        )
        if p.isdigit():
            prior = data.get(str(int(p) - 1), {}).get("期末现金及现金等价物余额")
            opening = data[p].get("期初现金及现金等价物余额")
            if prior and opening:
                delta = Decimal(opening["value"]) - Decimal(prior["value"])
                if abs(delta) > Decimal("0.01"):
                    warn(
                        p,
                        f"现金期初与上年期末相差 {abs(delta) / 10000:f} 万元",
                        ["期初现金及现金等价物余额"],
                        prior["evidence_ids"] + opening["evidence_ids"],
                        delta,
                    )
        flow = "经营活动产生的现金流量净额"
        for k in (flow, "净利润", "所有者权益合计"):
            if k in values and values[k] < 0:
                warn(p, k + "为负", [k])
        if flow in values and "净利润" in values and values[flow] * values["净利润"] < 0:
            warn(p, "净利润与经营现金流方向背离", ["净利润", flow])
        delta = {
            m["label"]: Decimal(m["value"])
            for m in metrics
            if m["period"] == p and m["value"] is not None
        }
        if delta.get("营业收入增减额", 0) > 0 > delta.get("净利润增减额", 0):
            warn(p, "增收减利", ["营业收入", "净利润"])
    return risks, missing
