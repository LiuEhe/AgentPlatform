"""授信草稿的本地主体、材料、财务及风险核验。"""

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from app.agents.due_diligence.credit import (
    FINANCIAL,
    MONEY,
    normalize_name,
    scoped_sources,
    validate_review_value,
)
from app.agents.due_diligence.subagents.finance.schemas import TYPES
from app.agents.due_diligence.subagents.tax.schemas import TYPES as TAX_TYPES

OPERATING = {
    "M01",
    "M11",
    "M12",
    "M16",
    "M17",
    "M18",
    "M19",
    "M20",
    "M26",
    "M36",
    "M38",
    "M67",
    "M68",
    "M69",
}
OPERATING_GROUPS = {"M16": "M18", "M67": "M12", "M68": "M12", "M69": "M18"}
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
    dates = set()
    for e in items:
        if e.get("source_field") in labels:
            value = e["value"].replace("年", "-").replace("月", "-").removesuffix("日")
            try:
                year, month, day = [int(n) for n in value.split("-")]
                parsed = date(year, month, day)
                if parsed > date.today():
                    return False
                dates.add(parsed)
            except (TypeError, ValueError, OverflowError):
                return False
    return len(dates) == 1


def risk_message(e):
    value = re.sub(r"\s+", "", e["value"])
    label = e.get("source_field", "")
    if label in {"逾期金额", "逾期次数"}:
        amount = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(?:元|万元|次)?", value.replace(",", ""))
        if amount and Decimal(amount[1]) == 0:
            return None
        return f"{label}：{value}，请核实发生期间及结清情况"
    remaining = re.sub(
        r"(?:不存在|未发现|未查询到|未查到|无|未有|没有|未被|未)(?:任何|当前|历史|被|列入|发生过|发生|发现)*"
        r"(?:逾期|失信|执行记录|被执行|涉诉|诉讼|不良(?:贷款|记录)?)"
        r"|逾期(?:金额|次数)?[：:为]?0(?:\.0+)?(?:元|次|天|笔)(?!\d)",
        "",
        value,
    )
    if not re.search(
        r"逾期|失信|被执行|未履行|涉诉|诉讼|立案|执行中|不良|呆账|核销|次级|可疑|损失|仲裁|未结清贷款",
        remaining,
    ):
        if e.get("type_id") != "M61":
            return None
    state = "历史记录" if re.search("历史|曾经|已结清|已履行|已结案|已撤诉", value) else "风险记录"
    return f"{state} · {label}：{value}"


def operating_periods(items):
    periods = set()
    for e in items:
        label = e.get("source_field", "")
        if not e.get("period") or not re.search(
            r"金额|价税合计|用电量|用水量|收款|实缴|销售额|营业额|流入|流出|收入|in_amount|out_amount|^amount$",
            label,
        ):
            continue
        match = re.fullmatch(
            r"([+-]?\d+(?:\.\d+)?)(?:元|万元|千瓦时|度|吨|立方米)?", e["value"].replace(",", "")
        )
        if match and Decimal(match[1]) != 0:
            periods.add(tuple(map(int, re.findall(r"\d+", e["period"]))))
    return periods


def _proves(kind, items):
    if kind in TAX_TYPES:
        return any(e.get("tax") for e in items)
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
    if kind in TYPES:
        return bool(keys & FINANCIAL)
    if kind == "M01":
        return any(
            e.get("contract")
            and not e["contract"].get("issue")
            and e["contract"].get("buyer")
            and e["contract"].get("seller")
            for e in items
        )
    if kind in OPERATING:
        return bool(operating_periods(items))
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
            found[row.get("subject"), row.get("scope"), row["period"]][key].add(value)
    for (_, _, period), values in found.items():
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
    reviewed_materials = {"complete", "completed", "review"}
    evidence = [
        row
        for m in active
        if m.get("status") in reviewed_materials
        for row in m.get("evidence", [])
    ]
    case_sources = scoped_sources(evidence, company)
    controllers = {
        normalize_name(e["value"])
        for e in evidence
        if e.get("field_key") == "实际控制人"
        and normalize_name(e.get("subject", "")) == company
        and company
    }
    confirmed = {
        key
        for key, field in fields.items()
        if field.get("confirmed")
        and validate_review_value(
            key,
            field.get("value"),
            field.get("evidence_ids", []),
            case_sources,
        )
    }
    pending_sources = {
        evidence_id
        for key, field in fields.items()
        if key not in confirmed
        for evidence_id in field.get("evidence_ids", [])
    }
    issues = []

    def issue(code, message, **context):
        issues.append({"code": code, "message": message, "blocking": True, **context})

    governance = False
    operating = defaultdict(set)
    types = set()
    scoped = []
    for material in active:
        kind, mid = material.get("type_id"), str(material["id"])
        items = material.get("evidence", [])
        context = {"material_id": mid}
        if material.get("status") not in reviewed_materials or not items:
            issue(
                "MATERIAL_INCOMPLETE", "打开原件检查内容。必要时请替换文件或重试识别。", **context
            )
            continue
        names = {normalize_name(e.get("subject", "")) for e in items} - {""}
        if kind == "M11":
            # Personal receipts are evaluated by the account and transaction review.
            items = [
                e for e in items if e.get("detail") and normalize_name(e["subject"]) == company
            ]
            if not items:
                continue
            names = {company}
        if kind in TAX_TYPES:
            items = [e for e in items if normalize_name(e["subject"]) == company and e.get("tax")]
            if not items:
                continue
            names = {company}
        expected = controllers if kind in PERSONAL else {company}
        if any(e.get("mixed_subjects") for e in items) or (expected and not names <= expected):
            issue(
                "SUBJECT_MISMATCH",
                "核对材料登记主体。主体不一致时，请替换或移出这份材料。",
                **context,
            )
            continue
        if kind in PERSONAL and names and not expected:
            issue(
                "SUBJECT_UNVERIFIED",
                "缺少能将该材料中的人员与本企业实际控制人对应的资料。",
                **context,
            )
            continue
        if not names:
            issue("SUBJECT_UNVERIFIED", "材料主体有待核验", **context)
            continue
        if kind in {"M21", "M49", "M61"}:
            for e in items:
                if e["field_key"] not in {"借款人征信情况及不良记录", "借款人涉诉情况"}:
                    continue
                if message := risk_message(e):
                    issue("CREDIT_RISK", message, blocking=False, evidence_id=e["id"], **context)
        if any(b.get("quality") == "partial" for b in material.get("blocks", [])) or any(
            e.get("incomplete") for e in items
        ):
            issue("PARTIAL_MATERIAL", "材料中有无法读取的页面", **context)
            continue
        if kind == "M99" or not _proves(kind, items):
            issue("MATERIAL_UNVERIFIED", "材料缺少可核验的业务内容或查询依据", **context)
            continue
        if kind in {"M04", "M35"}:
            governance |= any(
                e.get("source_field") in {"股东名称", "出资比例", "股东", "持股比例"} for e in items
            ) and bool(controllers)
        if kind in OPERATING:
            for period in operating_periods(items):
                operating[period].add(OPERATING_GROUPS.get(kind, kind))
        types.add(kind)
        scoped.extend(items)
        if any(e.get("quality") == "ocr" and e["id"] in pending_sources for e in items):
            issue("OCR_REVIEW_REQUIRED", "图像文字尚待人工对照原件", **context)
    for code, label, accepted in REQUIRED:
        if not (types & accepted) or (code == "GOVERNANCE" and not governance):
            issue(f"MISSING_{code}", f"请补充或核对{label}材料。", label=label)
    if not any(
        e.get("type_id") in TYPES and e.get("field_key") in FINANCIAL and e.get("type_id") != "M15"
        for e in scoped
    ) and not any(len(groups) >= 2 for groups in operating.values()):
        issue(
            "MISSING_FINANCIAL",
            "请补充财务报表或同一期间至少两类有金额或用量的经营证据。",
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
        label = key.replace("_借款人申请", "")
        if key not in confirmed:
            issue("FIELD_UNVERIFIED", f"请对照原件核验{label}。", field_key=key)
        elif not validate_review_value(
            key,
            field["value"],
            field["evidence_ids"],
            scoped,
        ):
            issue(
                "FIELD_EVIDENCE_INCOMPLETE",
                f"{label}已核对，还需补齐该字段的引用材料。",
                field_key=key,
            )
    for key, field in fields.items():
        if len(field.get("alternatives", [])) > 1 and key not in confirmed:
            issue("FIELD_CONFLICT", "同一字段有不同候选值", field_key=key)
    issues.extend(_amount_checks(scoped, case))
    return {"issues": issues}
