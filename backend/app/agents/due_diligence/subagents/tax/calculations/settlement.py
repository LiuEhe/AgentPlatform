from collections import defaultdict
from decimal import Decimal

from ..schemas import money, signature


def deduplicate(rows):
    groups = defaultdict(list)
    for row in rows:
        key = (
            row["subject_id"],
            row["kind"],
            row["item"],
            row["number"],
            row["start"],
            row["end"],
            row["line_no"],
            row["booked"] if not row["number"] else "",
            Decimal(row["amount"]) < 0,
        )
        groups[key].append(row)
    for group in groups.values():
        if len(group) == 1:
            continue
        if not group[0]["number"] or len({(r["amount"], r["booked"]) for r in group}) > 1:
            for row in group:
                row["excluded"] = "凭证重复或金额冲突，待核实"
        else:
            for row in group[1:]:
                row["excluded"] = "重复凭证"


def interval(row, basis):
    if basis == "treasury":
        return row["booked"], row["booked"]
    return row["start"], row["end"]


def settlement(payments, subjects, selection, warnings):
    year = str(selection["year"])
    gross = refund = Decimal(0)
    missing = list(warnings)
    refs = []
    facts = []
    per_subject = defaultdict(lambda: [Decimal(0), Decimal(0)])
    totals = defaultdict(lambda: [Decimal(0), Decimal(0)])
    months = defaultdict(set)
    by_id = {s["id"]: s for s in subjects}
    for row in payments:
        sid = row["subject_id"]
        kind = row["kind"]
        row["included"] = False
        if sid not in selection["subject_ids"] or kind not in selection["tax_kinds"]:
            continue
        start, end = interval(row, selection["date_basis"])
        if start and end and not (start[:4] <= year <= end[:4]):
            continue
        if row.get("excluded") == "重复凭证":
            continue
        if row.get("excluded"):
            missing.append(row["excluded"])
            facts.append([row["id"], row["excluded"]])
            continue
        if not start or not end or start[:4] != end[:4]:
            missing.append(f"{row['name']} · {kind} 日期缺失或跨年，未计入")
            facts.append([row["id"], start, end])
            continue
        row["included"] = True
        refs.append(row["id"])
        facts.append(
            [
                row[k]
                for k in (
                    "id",
                    "number",
                    "line_no",
                    "kind",
                    "item",
                    "booked",
                    "start",
                    "end",
                    "amount",
                    "coverage",
                    "quality",
                )
            ]
        )
        if row["quality"] in {"ocr", "vision", "partial"}:
            missing.append("请核对图像凭证原文")
        if row["amount"] == "0.00":
            missing.append("存在零金额凭证，请核对原始记录")
        if not row["number"]:
            missing.append("存在缺少原凭证号的缴税记录")
        amount = Decimal(row["amount"])
        if amount < 0:
            refund -= amount
            totals[kind][1] -= amount
            per_subject[sid][1] -= amount
        else:
            gross += amount
            totals[kind][0] += amount
            per_subject[sid][0] += amount
        if selection["date_basis"] == "treasury" and all(row["coverage"]):
            first, last = row["coverage"]
            if first <= start <= last:
                start = max(first, year + "-01-01")
                end = min(last, year + "-12-31")
        months[sid, kind].update(range(int(start[5:7]), int(end[5:7]) + 1))
    if not selection["subject_ids"]:
        missing.append("未能唯一识别授信申请企业，请选择纳税主体")
    if not selection["tax_kinds"]:
        missing.append("未选中可统计税种")
    for sid in selection["subject_ids"]:
        if sid not in by_id:
            missing.append("原采用主体失效，请重新选择")
            continue
        subject = by_id[sid]
        if subject["uncertain"]:
            missing.append(subject["name"] + " · 请核实税号与名称")
        for kind in selection["tax_kinds"]:
            gaps = sorted(set(range(1, 13)) - months[sid, kind])
            if gaps:
                detail = "全年" if len(gaps) == 12 else "、".join(map(str, gaps)) + " 月"
                missing.append(f"{subject['name']} · {kind} · {detail}缺少对应记录，请核实覆盖范围")
    if len(selection["subject_ids"]) > 1:
        missing.append("汇总多家主体，请核实汇总纳税与代缴，避免重复")
    if not refs:
        missing.append("所选范围没有可用完税凭证")
    missing = list(dict.fromkeys(missing))
    net = gross - refund
    value = net if selection["amount_basis"] == "net" else gross
    return dict(
        gross=money(gross),
        refund=money(refund),
        net=money(net),
        amount=money(value) if refs else None,
        missing=missing,
        evidence_ids=refs,
        by_kind=[
            dict(kind=k, gross=money(g), refund=money(r), net=money(g - r))
            for k, (g, r) in sorted(totals.items())
        ],
        by_subject=[
            dict(id=sid, gross=money(g), refund=money(r), net=money(g - r))
            for sid, (g, r) in per_subject.items()
        ],
        version=signature([selection, facts, missing, money(value)]),
    )
