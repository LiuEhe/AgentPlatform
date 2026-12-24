"""Keep different time, amount and entity bases visible in the same revision."""

from decimal import Decimal

from ..credit import normalize_name
from ..subagents.business.schemas import fmt


def cross_checks(result, business, metrics):
    tax = result["modules"]["tax"]
    checks = list(tax["checks"])
    for r in tax["filings"]:
        if (
            r.get("excluded")
            or r["kind"] != "销售额"
            or r["subject_id"] not in tax["selection"]["subject_ids"]
            or normalize_name(r["name"]) != result["subject_key"]
        ):
            continue
        rows = [
            i
            for i in business["invoices"]
            if not i.get("excluded")
            and i["direction"] == "销售"
            and r["start"] <= i["date"] <= r["end"]
        ]
        total = sum(Decimal(i["amount"]) for i in rows)
        checks.append(
            dict(
                label="申报销售额",
                period=r["period"],
                value=r["amount"],
                other="销项净开票额（不含税）",
                other_value=fmt(total) if rows else None,
                difference=None,
                reason="请核对票据完整性、未开票收入及更正申报",
                evidence_ids=[r["id"], *[i["id"] for i in rows]],
            )
        )
    lookup = {(m["period"], m["label"]): m for m in metrics if m.get("value") is not None}
    for (year, key), m in lookup.items():
        if not year.isdigit() or key not in {"销项开票不含税金额", "进项开票不含税金额"}:
            continue
        sales = key.startswith("销")
        for other in ("营业收入", "经营回款金额") if sales else ("营业成本", "经营支出金额"):
            right = lookup.get((year, other))
            checks.append(
                dict(
                    label=key,
                    period=year,
                    value=m["value"],
                    other=other,
                    other_value=right["value"] if right else None,
                    difference=None,
                    reason="请核对主体、覆盖期间、含税和确认时点"
                    if right
                    else "缺少同期间对照数据",
                    evidence_ids=m["evidence_ids"] + (right["evidence_ids"] if right else []),
                )
            )
    return checks
