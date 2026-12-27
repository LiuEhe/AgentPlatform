"""保留逐件依据。原始证件号仅在服务端参与比对。"""

from collections import defaultdict
from copy import deepcopy
from datetime import date

from ...review_basis import invalidate_missing, mask, review, signature
from ..calculations.ownership import end_date, ownership
from ..schemas import GROUPS, SHARE_FIELDS, TYPES


def profile(result, previous):
    company = result["subject_key"]
    decisions = deepcopy(previous.get("basic_decisions", {}))
    saved = decisions.setdefault(company, {})
    warnings = []
    blocked = {
        i.get("material_id")
        for i in result["issues"]
        if i["code"]
        in {
            "MATERIAL_UNVERIFIED",
            "PARTIAL_MATERIAL",
            "MATERIAL_INCOMPLETE",
            "SUBJECT_MISMATCH",
            "SUBJECT_UNVERIFIED",
        }
    }
    rows = [e for e in result["evidence"] if e["type_id"] in TYPES]
    if any(e.get("currency_unverified") for e in rows):
        warnings.append("申请币种尚未与建档人民币口径对齐，请核实原件。")
    if any(e["type_id"] == "M49" and e["material_id"] in blocked for e in rows):
        warnings.append("司法查询缺少有效结果、范围、日期或主体依据，不能推定无风险。")
    valid = [e for e in rows if e["reviewable"] and e["material_id"] not in blocked]
    allowed = {e["id"] for e in valid}
    identity_ids = defaultdict(set)
    expired = set()
    identity_sources = []
    for e in valid:
        if e["type_id"] == "M05":
            if e["field_key"] == "身份证号":
                identity_ids[e["subject"]].add(e["value"])
            if e["source_field"] == "有效期限":
                expires = end_date(e["value"])
                if expires and expires < date.today():
                    expired.add(e["material_id"])
            identity_sources.append((e["id"], e["value"]))
    if any(len(numbers) > 1 for numbers in identity_ids.values()):
        warnings.append("同名人员证件号有冲突，请分别核实。")
    if (
        expired
        or len(identity_ids) > 1
        or any(len(numbers) > 1 for numbers in identity_ids.values())
    ):
        result["fields"].pop("身份证号", None)
    shares, totals = ownership(valid, warnings)
    share_rows = {key: member for member in shares for key in member["ids"]}
    groups = defaultdict(list)
    evidence = []
    for e in rows:
        kind = e["type_id"]
        key = e["field_key"]
        label = e["source_field"]
        group = "identities" if key == "实际控制人" else GROUPS[kind]
        if kind == "M04" and label in SHARE_FIELDS:
            group = "shareholders"
        quoted = (
            mask(e["text"])
            if kind != "M05"
            else label + "：" + (mask(e["value"]) if label != "住址" else "已隐藏")
        )
        evidence.append(
            dict(
                id=e["id"],
                material_id=e["material_id"],
                file=mask(e["file_name"]),
                locator=e["locator"],
                text=quoted,
                eligible=e["id"] in allowed,
                group=group,
            )
        )
        if e["id"] not in allowed or label == "住址":
            continue
        if label in ("营业期限", "有效期限", "有效期至"):
            expires = end_date(e["value"])
            if expires and expires < date.today():
                warnings.append(mask(e["file_name"]) + " 已超过有效期，请补充新证件。")
        scope = (
            e["material_id"]
            if kind in {"M05", "M49"} or group == "shareholders" or e.get("approval")
            else ""
        )
        if group == "shareholders":
            if e["id"] not in share_rows:
                continue
            scope = (scope, share_rows[e["id"]]["股东名称"])
        groups[group, key or label, scope].append(e)
    fields = []
    verified = set()
    for (group, label, scope), sources in groups.items():
        key = sources[0]["field_key"]
        options = [
            dict(
                id=e["id"], file=mask(e["file_name"]), locator=e["locator"], value=mask(e["value"])
            )
            for e in sources
        ]
        conflict = len({e["value"] for e in sources}) > 1
        approval = any(e.get("approval") for e in sources)
        row = dict(
            id=signature([company, group, label, scope]),
            group=group,
            label=label,
            key=key,
            options=options,
            value="" if conflict else options[0]["value"],
            conflict=conflict,
            approval=approval,
        )
        basis = [(e["id"], e["value"], e["text"]) for e in sources]
        if key == "实际控制人":
            basis.extend(identity_sources)
            basis.extend(sorted(expired))
        if group == "judicial":
            basis.extend((e["id"], e["value"]) for e in valid if e["material_id"] == scope)
        edit = review(row, saved, basis)
        if edit:
            chosen = next(e for e in sources if e["id"] == edit["evidence_id"])
            row["selected"] = chosen["id"]
            value = edit.get("value") or chosen["value"]
            row["value"] = mask(value)
            if (
                key
                and key in result["fields"]
                and group not in ("shareholders",)
                and key != "身份证号"
            ):
                result["fields"][key].update(
                    value=value, confirmed=True, source="review", evidence_ids=[chosen["id"]]
                )
                verified.add(key)
        if key == "主要股东" and group == "shareholders":
            share_rows[sources[0]["id"]]["fact"] = row
        fields.append(row)
    # 司法表述保留每份原件的日期和查询边界，不把一次查询扩大为全面结论。
    findings = []
    references = []
    for row in fields:
        if row["group"] != "judicial" or row["key"] != "借款人涉诉情况" or not row["value"]:
            continue
        ids = [row["selected"]] if "selected" in row else [o["id"] for o in row["options"]]
        mid = next(e["material_id"] for e in valid if e["id"] == ids[0])
        context = [
            e
            for e in valid
            if e["material_id"] == mid and e["source_field"] in {"查询日期", "查询范围", "查询平台"}
        ]
        findings.append(" · ".join([*(e["value"] for e in context), row["value"]]))
        references.extend([*ids, *(e["id"] for e in context)])
    judicial = result["fields"].get("借款人涉诉情况")
    if (
        judicial
        and findings
        and all(e["type_id"] == "M49" for e in valid if e["field_key"] == "借款人涉诉情况")
        and not any(e["type_id"] == "M61" for e in result["evidence"])
    ):
        judicial.update(value="。".join(findings), source="evidence", evidence_ids=references)
    invalidate_missing(saved, fields)
    if not shares:
        warnings.append("缺少股东明细，不能推定控制关系。")
    if len(valid) < len(rows):
        warnings.append("存在主体或资料待核验的来源，详见原文依据。")
    missing = [
        i["message"]
        for i in result["issues"]
        if i["code"].startswith("MISSING_") and i["code"] != "MISSING_FINANCIAL"
    ]
    summary = dict(
        status="empty" if not valid else "review" if warnings or missing else "ready",
        fields=[r for r in fields if r["group"] in ("company", "application", "identities")],
        totals=totals,
        warnings=list(dict.fromkeys(warnings)),
        missing=missing,
        conflicts=sum(r["conflict"] and r["review"] != "已核实" for r in fields),
        count=len(valid),
        version=signature([company, fields, totals, warnings, missing]),
    )
    details = dict(
        basic_shareholders=shares,
        basic_identities=[r for r in fields if r["group"] == "identities"],
        basic_judicial=[r for r in fields if r["group"] == "judicial"],
        basic_evidence=evidence,
        fields=fields,
        expired=sorted(expired),
    )
    return dict(
        basic_decisions=decisions,
        basic_details=details,
        basic_summary=summary,
        fields=result["fields"],
        issues=[
            i
            for i in result["issues"]
            if not (
                i["code"] in {"FIELD_UNVERIFIED", "FIELD_CONFLICT"}
                and i.get("field_key") in verified
            )
        ],
    )
