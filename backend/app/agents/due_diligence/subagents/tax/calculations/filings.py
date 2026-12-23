from collections import defaultdict
from decimal import Decimal

from ..schemas import CIT, VAT, money


def prepare(rows):
    """A correction supersedes a whole form, including fields omitted from its replacement."""
    groups = defaultdict(list)
    for row in rows:
        row["category"] = (
            CIT
            if CIT in row["form"] or "A100000" in row["form"] or "A200000" in row["form"]
            else VAT
        )
        row["scope"] = row["form"].split("更正")[0].strip("() ")
        key = (
            row["subject_id"],
            row["category"],
            row["start"],
            row["end"],
            row["basis"],
            row["scope"],
        )
        groups[key].append(row)
    for group in groups.values():
        corrections = {r["form_id"] for r in group if r["corrected"]}
        for row in group:
            if len(corrections) > 1:
                row["excluded"] = "多份更正，待核实"
            elif corrections and not row["corrected"]:
                row["excluded"] = "已更正"
        fields = defaultdict(list)
        for r in group:
            if not r.get("excluded"):
                fields[r["kind"]].append(r)
        for items in fields.values():
            if len({r["amount"] for r in items}) > 1:
                for r in items:
                    r["excluded"] = "同栏金额冲突"
            else:
                for r in items[1:]:
                    r["excluded"] = "重复申报"


def metric(label, value, refs, **extra):
    return dict(
        label=label,
        value=money(value) if value is not None else None,
        evidence_ids=[i for r in refs for i in r.get("sources", [r["id"]])],
        **extra,
    )


def summaries(rows):
    periods = defaultdict(dict)
    for r in rows:
        if r.get("excluded"):
            continue
        key = r["subject_id"], r["category"], r["scope"], r["basis"], r["start"], r["end"]
        fields = periods[key]
        if r["kind"] not in fields:
            fields[r["kind"]] = r
        elif fields[r["kind"]] and fields[r["kind"]]["amount"] != r["amount"]:
            fields[r["kind"]] = None
    result = []
    parts = ("适用税率计税销售额", "按简易办法计税销售额", "免抵退办法出口销售额", "免税销售额")
    for fields in periods.values():
        if "销售额" in fields or not all(fields.get(k) for k in parts):
            continue
        sources = [fields[k] for k in parts]
        if len({r["form_id"] for r in sources}) != 1:
            continue
        fields["销售额"] = dict(
            sources[0],
            amount=money(sum(Decimal(r["amount"]) for r in sources)),
            sources=[r["id"] for r in sources],
        )
    cumulative = {}
    for (sid, category, scope, basis, start, end), fields in sorted(periods.items()):
        sales = "销售额" if category == VAT else "营业收入"
        base = fields.get(sales)
        if not base:
            continue

        def add(label, value, refs, unit="%", *, context=base):
            result.append(
                metric(
                    label,
                    value,
                    refs,
                    subject_id=context["subject_id"],
                    category=context["category"],
                    start=context["start"],
                    end=context["end"],
                    unit=unit,
                )
            )

        amount = Decimal(base["amount"])
        if base.get("sources"):
            add("申报销售额（主表分项合计）", amount, [base], "元")
        due = fields.get("应纳税额合计")
        if category == VAT and due and amount > 0:
            add("申报增值税负担观察值", Decimal(due["amount"]) * 100 / amount, [due, base])
        year = int(start[:4])
        prior = periods.get(
            (sid, category, scope, basis, str(year - 1) + start[4:], str(year - 1) + end[4:]), {}
        ).get(sales)
        if prior and Decimal(prior["amount"]) > 0:
            add(sales + "同比增长率", (amount / Decimal(prior["amount"]) - 1) * 100, [base, prior])
        if base["basis"] == "累计":
            key = (sid, category, scope, year)
            prev = cumulative.get(key)
            step = int(end[5:7]) - int(prev["end"][5:7]) if prev else 0
            if prev and (
                (step == 1 and base["frequency"] != "季度")
                or (step == 3 and base["frequency"] == "季度" and prev["frequency"] == "季度")
            ):
                add(sales + "较前次累计增量", amount - Decimal(prev["amount"]), [prev, base], "元")
            cumulative[key] = base
    return result


def compare(filings, payments, finance, applicant, selected):
    scope = finance.get("report_scope")
    scope_data = finance.get("scopes", {}).get(scope, {})
    metrics = {
        (m["label"], m["period"]): m
        for m in scope_data.get("metrics", [])
        if m["value"] is not None
    }
    checks = []
    obligations = defaultdict(list)
    for p in payments:
        if not p.get("excluded") and p["start"]:
            obligations[p["subject_id"], p["kind"], p["start"], p["end"]].append(p)
    for r in filings:
        if r.get("excluded") or r["subject_id"] not in selected:
            continue
        kind = r["kind"]
        if kind not in ("营业收入", "利润总额", "销售额", "应补退税额", "已缴税额"):
            continue
        reason = ""
        ids = [r["id"]]
        right = None
        if kind in ("应补退税额", "已缴税额"):
            other = "同税种所属期实缴净额"
            linked = obligations[r["subject_id"], r["category"], r["start"], r["end"]]
            if linked:
                right = sum(Decimal(p["amount"]) for p in linked)
                ids.extend(p["id"] for p in linked)
            if not linked or kind != "已缴税额":
                reason = "请核实对应凭证、预缴、退补与跨期结算"
        else:
            label = "利润总额" if kind == "利润总额" else "营业收入"
            year = r["end"][:4]
            other = f"{scope or '未选财报'} · {year} 年{label}"
            m = metrics.get((label, year))
            if m:
                right = Decimal(m["value"])
                ids.extend(m["evidence_ids"])
            if scope not in ("单体", "母公司") or r["subject_id"] != applicant:
                reason = "主体范围未对齐，请核实财报口径及内部交易抵销"
            elif r["period"] != year or not m:
                reason = "缺少同期间、同口径财报金额"
            elif "预缴" in r["form"] or "A200000" in r["form"]:
                reason = "预缴申报需核实年度汇算及调整"
            elif kind == "销售额":
                reason = "核实增值税销售范围、未开票及跨期调整后再比较"
        if not r["tax_id"] or r["quality"] in {"ocr", "vision", "partial"}:
            reason = "请先核实纳税人识别号和原件"
        left = Decimal(r["amount"])
        diff = right - left if not reason and right is not None else None
        checks.append(
            dict(
                subject_id=r["subject_id"],
                period=r["period"],
                label=r["category"] + " · " + kind,
                value=r["amount"],
                other=other,
                other_value=money(right) if right is not None else None,
                difference=money(diff) if diff is not None else None,
                rate=money(diff * 100 / left) if diff is not None and left > 0 else None,
                reason=reason,
                evidence_ids=ids,
            )
        )
    return checks
