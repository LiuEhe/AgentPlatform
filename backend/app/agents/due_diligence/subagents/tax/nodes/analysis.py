from collections import defaultdict
from datetime import date

from ..calculations.filings import compare, prepare, summaries
from ..calculations.settlement import deduplicate, settlement
from ..schemas import DEFAULT_TAXES, RECEIPT, TYPES, signature


def collect(evidence, materials, company):
    from ....credit import normalize_name

    subjects = {}
    names = defaultdict(set)
    tax_ids = defaultdict(set)
    payments = []
    filings = []
    warnings = []
    for item in materials:
        if not item["included"] or item.get("type_id") not in TYPES:
            continue
        if item.get("status") not in {"complete", "review"} or not any(
            e.get("tax") for e in item.get("evidence", [])
        ):
            warnings.append(item["file_name"] + " 尚无可核实的税务明细，请补充或重新识别")
        elif item.get("error") or any(
            b.get("quality") == "partial" or b.get("tax_incomplete") for b in item.get("blocks", [])
        ):
            warnings.append(item["file_name"] + " 存在未能核实的内容，请对照原件")
    for e in evidence:
        if e["type_id"] not in TYPES or not e.get("tax"):
            continue
        t = e["tax"]
        name = normalize_name(e["subject"])
        tax_id = t["tax_id"]
        sid = signature([name, tax_id])[:24]
        names[name].add(sid)
        if tax_id:
            tax_ids[tax_id].add(sid)
        subjects[sid] = dict(id=sid, name=e["subject"], tax_id=tax_id)
        row = dict(
            t,
            id=e["id"],
            subject_id=sid,
            name=e["subject"],
            period=e["period"],
            quality=e.get("quality", ""),
            file_name=e["file_name"],
            locator=e["locator"],
            text=e["text"],
            material_id=e["material_id"],
        )
        (payments if t["form"] == RECEIPT else filings).append(row)
    for s in subjects.values():
        s["uncertain"] = (
            not s["tax_id"]
            or len(names[normalize_name(s["name"])]) > 1
            or len(tax_ids[s["tax_id"]]) > 1
        )
    matches = names[company]
    applicant = next(iter(matches)) if len(matches) == 1 else None
    if applicant and len(tax_ids[subjects[applicant]["tax_id"]]) > 1:
        applicant = None
    deduplicate(payments)
    prepare(filings)
    return dict(
        subjects=list(subjects.values()),
        applicant=applicant,
        payments=payments,
        filings=filings,
        kinds=sorted({r["kind"] for r in payments}),
        warnings=list(dict.fromkeys(warnings)),
        indicators=summaries(filings),
    )


def recalculate_tax(result, materials, previous, selection=None):
    company = result["subject_key"]
    prior = (
        previous.get("modules", {}).get("tax", {}) if company == previous.get("subject_key") else {}
    )
    decision = previous.get("tax_decisions", {}).get(company, {})
    data = collect(result["evidence"], materials, company)
    applicant = data["applicant"]
    year = prior.get("base_year") or date.today().year - 1
    default = dict(
        year=year,
        subject_ids=[applicant] if applicant else [],
        date_basis="treasury",
        amount_basis="net",
        tax_kinds=sorted(
            {
                p["kind"]
                for p in data["payments"]
                if p["subject_id"] == applicant and p["kind"] in DEFAULT_TAXES
            }
        ),
    )
    choice = selection or decision.get("selection") or default
    data["years"] = sorted(
        {year, choice["year"]}
        | {
            int(r[k][:4])
            for r in data["payments"] + data["filings"]
            for k in ("start", "end", "booked")
            if r[k]
        },
        reverse=True,
    )
    invalid_subjects = set(choice["subject_ids"]) - {s["id"] for s in data["subjects"]}
    invalid_kinds = set(choice["tax_kinds"]) - set(data["kinds"])
    if invalid_subjects:
        data["warnings"].append("已采用的纳税主体失效，请重新选择")
    if invalid_kinds:
        data["warnings"].append("原选税种已缺少凭证，请重新选择")
    if invalid_subjects or invalid_kinds:
        choice = dict(
            choice,
            subject_ids=sorted(set(choice["subject_ids"]) - invalid_subjects),
            tax_kinds=sorted(set(choice["tax_kinds"]) - invalid_kinds),
        )
    totals = settlement(data["payments"], data["subjects"], choice, data["warnings"])
    if choice["year"] != year:
        totals["missing"].append(
            f"选择的 {choice['year']} 年与默认上年 {year} 不同，请核实调查年度"
        )
    if (
        decision.get("confirmation")
        and decision.get("selection") == choice
        and decision["confirmation"] != totals["version"]
        and not totals["missing"]
    ):
        totals["missing"].append("已确认的统计依据发生变化，请重新确认")
    confirmed = decision.get("confirmation") == totals["version"]
    allowed = bool(totals["amount"] is not None and (not totals["missing"] or confirmed))
    checks = compare(
        data["filings"],
        data["payments"],
        result["modules"]["finance"],
        applicant,
        choice["subject_ids"],
    )
    relevant = [
        m
        for m in data["indicators"]
        if m["subject_id"] in choice["subject_ids"] and m["end"][:4] == str(choice["year"])
    ]
    key = signature([totals["version"], checks, relevant, allowed])
    same = prior.get("signature") == key
    names = [s["name"] for s in data["subjects"] if s["id"] in choice["subject_ids"]]
    label = "实际入退库日期" if choice["date_basis"] == "treasury" else "税款所属期"
    label += " · " + ("实缴净额" if choice["amount_basis"] == "net" else "实缴总额")
    return dict(
        data,
        **totals,
        selection=choice,
        base_year=year,
        checks=checks,
        confirmed=confirmed,
        invalid_scope=bool(invalid_subjects or invalid_kinds),
        status="empty"
        if not data["subjects"] and not data["warnings"]
        else "review"
        if totals["missing"] or any(c["reason"] or c["difference"] != "0.00" for c in checks)
        else "complete",
        label=label,
        selected_names=names,
        adopted=allowed,
        signature=key,
        text=prior.get("text", "") if same else "",
        stale=bool(prior.get("stale") or (prior.get("text") and not same)),
        model_error=bool(same and prior.get("model_error")),
    )


def public_summary(tax):
    return {
        key: value
        for key, value in tax.items()
        if key not in {"payments", "filings", "checks", "indicators"}
    }
