"""授信草稿与正式报告共用的本地主体、材料、财务及风险核验。"""

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from app.agents.due_diligence.credit import (
    FINANCIAL,
    MONEY,
    normalize_name,
    validate_review_value,
)

OPERATING = {"M01", "M11", "M12", "M16", "M17", "M18", "M19", "M20", "M26", "M36", "M38"}
CRITICAL = (
    "申请人名称",
    "统一社会信用代码",
    "申请授信额度",
    "授信用途_借款人申请",
    "期限_借款人申请",
    "利率_借款人申请",
    "借款人征信情况及不良记录",
    "借款人涉诉情况",
)
REQUIRED = (
    ("BORROWER_IDENTITY", "借款主体与经营资格", {"M03", "M35"}),
    ("GOVERNANCE", "股权与实际控制人", {"M04", "M35"}),
    ("REQUEST", "本次授信申请方案", {"M31"}),
    ("CONTROLLER", "实际控制人身份证明", {"M05"}),
    ("CREDIT", "征信及负债风险", {"M21"}),
    ("LITIGATION", "司法及公共风险查询", {"M49", "M61"}),
)
CONDITIONAL = (
    (
        "PREMISES",
        "经营场所依据",
        ("租赁场所", "自有场所", "租赁厂房", "自有厂房"),
        {"M07", "M06", "M27"},
    ),
    ("FAMILY", "家庭与婚姻信息", ("配偶担保", "共同财产"), {"M08", "M09"}),
    (
        "GUARANTEE",
        "担保与抵押依据",
        ("保证担保", "抵押", "质押", "第三方保证"),
        {"M23", "M27", "M29", "M30", "M44", "M45", "M46", "M59"},
    ),
    ("ONSITE", "现场调查记录", ("需现场", "现场核验", "需实地调查"), {"M51", "M52"}),
)
PERSONAL = {"M02", "M05", "M06", "M08", "M09", "M27", "M33", "M34"}


def _amount(value):
    match = re.fullmatch(MONEY, value)
    if match:
        return Decimal(match[1]) * (10000 if match[2] == "万元" else 1)
    return None


def _has_date(items, labels):
    for e in items:
        if e.get("source_field") in labels:
            value = e["value"].replace("年", "-").replace("月", "-").removesuffix("日")
            try:
                year, month, day = [int(n) for n in value.split("-")]
                date(year, month, day)
                return True
            except (TypeError, ValueError, OverflowError):
                pass
    return False


def _proves(kind, items):
    keys = {e.get("field_key") for e in items}
    labels = {e.get("source_field") for e in items}
    if kind == "M05":
        return "姓名" in labels and "身份证号" in keys
    if kind == "M21":
        return "借款人征信情况及不良记录" in keys and _has_date(items, {"报告日期"})
    if kind == "M49":
        return "借款人涉诉情况" in keys and "查询范围" in labels and _has_date(items, {"查询日期"})
    if kind == "M61":
        return "借款人涉诉情况" in keys and "案号" in labels and _has_date(items, {"文书日期"})
    if kind == "M31":
        return "申请授信额度" in keys
    if kind == "M39":
        return bool(keys & FINANCIAL)
    if kind in OPERATING:
        return any(
            e.get("period")
            and e.get("source_field")
            and e["source_field"] not in {"企业名称", "统计期间", "报表期间", "单位", "币种"}
            and re.search(r"[0-9]", e["value"])
            for e in items
        )
    return any(e.get("source_field") for e in items)


def _amount_checks(evidence, case):
    found = defaultdict(lambda: defaultdict(set))
    issues = []
    for row in evidence:
        key = row["field_key"]
        if not key:
            continue
        value = _amount(row["value"])
        if value is None:
            continue
        if key == "申请授信额度" and value != Decimal(str(case["amount_wan"])) * 10000:
            issues.append(
                {
                    "code": "REQUEST_AMOUNT_MISMATCH",
                    "message": "申请原件金额与建档金额不符",
                    "material_id": row["material_id"],
                    "field_key": key,
                    "blocking": True,
                }
            )
        elif key in FINANCIAL and row.get("period"):
            found[row.get("subject"), row["period"]][key].add(value)
    for (_, period), values in found.items():
        keys = ("资产总计", "负债合计", "所有者权益合计")
        if all(len(values[k]) == 1 for k in keys):
            assets, debt, equity = (next(iter(values[k])) for k in keys)
            if abs(assets - debt - equity) > Decimal("0.01"):
                issues.append(
                    {
                        "code": "BALANCE_MISMATCH",
                        "message": f"{period}资产与负债及权益合计不符",
                        "field_key": "资产总计",
                        "blocking": True,
                    }
                )
    return issues


def evaluate(case, materials, fields):
    if not isinstance(fields, dict):
        fields = {row["field_key"]: row for row in fields}
    company = normalize_name(case.get("company_name", ""))
    active = [m for m in materials if m.get("included", True)]
    evidence = [row for m in active for row in m.get("evidence", [])]
    controllers = {
        normalize_name(e["value"])
        for e in evidence
        if e.get("field_key") == "实际控制人"
        and normalize_name(e.get("subject", "")) == company
        and company
    }
    issues = []

    def issue(code, message, **context):
        issues.append({"code": code, "message": message, "blocking": True, **context})

    matched = conflict = governance = False
    types = set()
    scoped = []
    for material in active:
        kind, mid = material.get("type_id"), str(material["id"])
        items = material.get("evidence", [])
        context = {"material_id": mid}
        if material.get("status") not in {"complete", "completed", "review"} or not items:
            issue(
                "MATERIAL_INCOMPLETE", "打开原件检查内容。必要时请替换文件或重试识别。", **context
            )
            continue
        names = {normalize_name(e.get("subject", "")) for e in items} - {""}
        expected = controllers if kind in PERSONAL else {company}
        if any(e.get("mixed_subjects") for e in items) or (names and not names <= expected):
            conflict = True
            issue(
                "SUBJECT_MISMATCH",
                "核对材料登记主体。主体不一致时，请替换或移出这份材料。",
                **context,
            )
            continue
        if not names:
            issue("SUBJECT_UNVERIFIED", "材料主体有待核验", **context)
            continue
        if kind in {"M03", "M35"}:
            matched |= any(
                e.get("field_key") == "申请人名称" and normalize_name(e["value"]) == company
                for e in items
            )
        if any(b.get("quality") == "partial" for b in material.get("blocks", [])):
            issue("PARTIAL_MATERIAL", "材料中有无法读取的页面", **context)
            continue
        if kind == "M99" or not _proves(kind, items):
            issue("MATERIAL_UNVERIFIED", "材料缺少可核验的业务内容或查询依据", **context)
            continue
        if kind in {"M04", "M35"}:
            governance |= any(
                e.get("source_field") in {"股东名称", "出资比例", "股东", "持股比例"} for e in items
            ) and bool(controllers)
        types.add(kind)
        scoped.extend(items)
        if any(
            e.get("quality") == "ocr"
            and e.get("field_key")
            and not any(
                f.get("confirmed") and e["id"] in f.get("evidence_ids", []) for f in fields.values()
            )
            for e in items
        ):
            issue("OCR_REVIEW_REQUIRED", "图像文字尚待人工对照原件", **context)
        if kind in {"M21", "M49", "M61"}:
            for e in items:
                if e["field_key"] not in {"借款人征信情况及不良记录", "借款人涉诉情况"}:
                    continue
                if re.search(r"当前逾期|存在逾期|列入失信|存在被执行|未履行生效", e["value"]):
                    issue("CREDIT_RISK", "存在待处理的授信风险事项", **context)
    for code, label, accepted in REQUIRED:
        if not (types & accepted) or (code == "GOVERNANCE" and not governance):
            issue(f"MISSING_{code}", f"请补充或核对{label}材料。", label=label)
    if "M39" not in types and len(types & OPERATING) < 2:
        issue(
            "MISSING_FINANCIAL",
            "请补充财务报表或至少两类可交叉验证的经营证据。",
            label="财务或经营材料",
        )
    conditions = " ".join(
        e["value"]
        for e in scoped
        if e.get("source_field")
        in {
            "担保方式",
            "经营场所",
            "经营模式",
            "附加条件",
            "经营地址",
            "用途",
        }
    )
    for code, label, triggers, accepted in CONDITIONAL:
        if any(token in conditions for token in triggers) and not (types & accepted):
            issue(f"MISSING_{code}", f"请补充{label}。", label=label)
    for key in CRITICAL:
        field = fields.get(key, {})
        if not (
            field.get("confirmed")
            and validate_review_value(
                key,
                field.get("value"),
                field.get("evidence_ids", []),
                scoped,
            )
        ):
            label = key.replace("_借款人申请", "")
            issue("FIELD_UNVERIFIED", f"请对照原件核验{label}。", field_key=key)
    for key, field in fields.items():
        if len(field.get("alternatives", [])) > 1 and not (
            field.get("confirmed")
            and validate_review_value(
                key, field.get("value"), field.get("evidence_ids", []), scoped
            )
        ):
            issue("FIELD_CONFLICT", "同一字段有不同候选值", field_key=key)
    issues.extend(_amount_checks(scoped, case))
    draft_ready = bool(company and matched and not conflict)
    return {
        "issues": issues,
        "draft_ready": draft_ready,
        "formal_ready": draft_ready and not issues,
    }
