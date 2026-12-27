"""授信材料分类、可定位事实和模板字段候选。目录取自参考提交 2eae2bf。"""

import json
import re
import unicodedata
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from app.agents.due_diligence.nodes.routing import professional_route
from app.agents.due_diligence.subagents.finance.extraction.statements import extract_statements
from app.agents.due_diligence.subagents.finance.schemas import (
    DISCLOSURES,
    FINANCIAL,
    MONEY,
    PERIOD,
    TYPES,
)
from app.agents.due_diligence.subagents.tax.extraction.documents import extract_tax
from app.agents.due_diligence.subagents.tax.nodes.analysis import recalculate_tax
from app.agents.due_diligence.subagents.tax.schemas import LABELS, SLOT, signature

_CATALOG = {
    row["id"]: row
    for row in json.loads(
        Path(__file__).with_name("nodes").joinpath("material_catalog.json").read_text("utf-8")
    )
}
MATERIAL_TYPES = {key: row["name"] for key, row in _CATALOG.items()}
MATERIAL_OPTIONS = {
    key: {"name": row["name"], "aliases": row["aliases"]} for key, row in _CATALOG.items()
}
SELECTABLE_MATERIAL_TYPES = (
    "M05",
    "M08",
    "M09",
    "M03",
    "M04",
    "M31",
    "M49",
    "M67",
    "M68",
    "M69",
    "M01",
    "M06",
    "M02",
    "M11",
    "M18",
    "M16",
    "M10",
    "M38",
    "M21",
    "M32",
    "M07",
    *TYPES,
    "M51",
)
_UNKNOWN = {"", "未知", "待补充", "待核验", "不详", "暂无", "暂无数据", "空", "无数据", "-", "xxx"}
_DIRECT = {
    "M03": {
        "名称": "申请人名称",
        "企业名称": "申请人名称",
        "公司名称": "申请人名称",
        "申请人名称": "申请人名称",
        "法定代表人": "法人代表",
        "法人代表": "法人代表",
        "统一社会信用代码": "统一社会信用代码",
        "成立日期": "成立时间",
        "成立时间": "成立时间",
        "注册资本": "注册资本",
        "经营范围": "经营范围",
        "住所": "经营地址",
        "经营地址": "经营地址",
        "企业性质": "企业性质",
    },
    "M04": {
        "公司名称": "申请人名称",
        "统一社会信用代码": "统一社会信用代码",
        "注册资本": "注册资本",
        "股东名称": "主要股东",
        "出资比例": "股权比例",
        "实际控制人": "实际控制人",
        "法定代表人": "法人代表",
        "住所": "经营地址",
        "经营范围": "经营范围",
    },
    "M05": {"证件号码": "身份证号", "公民身份号码": "身份证号"},
    "M07": {"建筑面积": "建筑面积", "租赁期限": "租期", "用地面积": "用地面积"},
    "M31": {
        "申请授信额度": "申请授信额度",
        "申请利率": "利率_借款人申请",
        "申请产品": "申请产品",
        "申请期限": "期限_借款人申请",
        "申请用途": "授信用途_借款人申请",
        "申请事项": "申请产品",
        "申请金额": "申请授信额度",
        "申请执行利率": "利率_借款人申请",
        "期限": "期限_借款人申请",
        "利率": "利率_借款人申请",
        "用途": "授信用途_借款人申请",
        "实际控制人": "实际控制人",
        "担保方式": "担保方式_借款人申请",
        "最终等级": "信用等级",
    },
    "M35": {
        "企业名称": "申请人名称",
        "统一社会信用代码": "统一社会信用代码",
        "成立日期": "成立时间",
        "法定代表人": "法人代表",
        "经营地址": "经营地址",
        "经营范围": "经营范围",
        "主营业务": "主要产品",
        "员工人数": "员工人数",
        "实际控制人": "实际控制人",
        "股东名称": "主要股东",
        "持股比例": "股权比例",
        "出资比例": "股权比例",
        "企业性质": "企业性质",
    },
    "M36": {"人数": "员工人数"},
    "M49": {"查询结果": "借款人涉诉情况", "处理结果": "借款人涉诉情况"},
    "M61": {"裁判结果": "借款人涉诉情况", "执行状态": "借款人涉诉情况"},
}
_SUBJECT_LABELS = {"企业名称", "申请人名称", "借款人名称", "编制单位", "公司名称"}
_PERIOD_LABELS = {"报表期间", "会计期间", "统计期间", "计费期间"}
_IDENTITY_OCR_LINE = re.compile(r"(姓\s*名|公\s*民\s*身\s*份\s*号\s*码|证\s*件\s*号\s*码)\s*(\S.*)")
_IDENTITY_OCR_NAME = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\U00020000-\U000323af·]{2,30}")
PERSONAL = {"M02", "M05", "M06", "M08", "M09", "M27", "M33", "M34"}


def _value_ok(key, value):
    if not isinstance(value, str) or not 0 < len(value) <= 500 or value.lower() in _UNKNOWN:
        return False
    if any(c in value for c in ("\ufffd", "{{", "}}", "\x00")):
        return False
    if key in FINANCIAL or key == "申请授信额度":
        match = re.fullmatch(MONEY, value)
        return bool(match and (key != "申请授信额度" or Decimal(match[1]) > 0))
    if key == "利率_借款人申请":
        return bool(re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,4})?%", value))
    if key == "期限_借款人申请":
        return bool(re.fullmatch(r"[1-9][0-9]{0,2}(?:个月|月|年|天)", value))
    if key == "员工人数":
        return bool(re.fullmatch(r"[1-9][0-9]{0,4}人?", value))
    if key == "统一社会信用代码":
        return bool(re.fullmatch(r"[0-9A-HJ-NPQRTUWXY]{18}", value))
    if key == "身份证号":
        return bool(re.fullmatch(r"[1-9][0-9]{16}[0-9Xx]", value))
    return True


def _pairs(text, *, identity_ocr=False):
    for line in text.splitlines():
        for cell in re.split(r"[；;]", line):
            match = re.fullmatch(r"\s*([^：:\t]{1,50})[：:\t]\s*([^\t]+?)\s*", cell)
            if match:
                yield match[1].strip(), match[2].strip(), cell.strip()
                continue
            if identity_ocr and (match := _IDENTITY_OCR_LINE.fullmatch(cell.strip())):
                label = "".join(match[1].split())
                value = match[2]
                if label != "姓名":
                    value = "".join(value.split())
                if label != "姓名" or _IDENTITY_OCR_NAME.fullmatch(value):
                    yield label, value, cell.strip()


def extraction_labels(type_id, *, for_model=False):
    row = _CATALOG.get(type_id, _CATALOG["M99"])
    subjects = set(row["subjects"]) | _SUBJECT_LABELS
    if for_model and type_id == "M04":
        return subjects, set(row["fields"]) | {"实际控制人"}
    accepted = set(row["fields"]) | _DIRECT.get(type_id, {}).keys() | subjects | _PERIOD_LABELS
    if professional_route(type_id) == "business":
        from .subagents.business.schemas import ALIASES

        accepted |= ALIASES.keys()
    if professional_route(type_id) == "finance":
        accepted |= FINANCIAL | DISCLOSURES | {"报表口径", "币种", "单位"}
    if professional_route(type_id) == "tax":
        accepted |= LABELS
    return subjects, accepted


def extract_evidence(material_id, type_id, blocks, *, model_entries=(), company_name=""):
    if professional_route(type_id) == "basic_diligence":
        from .subagents.basic_diligence.extraction.documents import extract_basic

        return extract_basic(
            dict(
                material_id=str(material_id),
                type_id=type_id,
                blocks=blocks,
                model_entries=model_entries,
                company_name=company_name,
            )
        )
    if professional_route(type_id) == "credit_report":
        from .subagents.credit_report.extraction.pages import header

        return header(material_id, type_id, blocks)
    if professional_route(type_id) == "bank_flow":
        from .subagents.bank_flow.extraction.statements import extract_bank

        return extract_bank(
            dict(material_id=str(material_id), type_id=type_id, blocks=blocks, model_entries=[])
        )
    if professional_route(type_id) == "finance":
        return extract_statements(
            dict(
                material_id=str(material_id),
                type_id=type_id,
                blocks=blocks,
                model_entries=list(model_entries),
            )
        )
    if professional_route(type_id) == "tax":
        return extract_tax(
            dict(
                material_id=str(material_id),
                type_id=type_id,
                blocks=blocks,
                model_entries=list(model_entries),
            )
        )
    if professional_route(type_id) == "business":
        from .subagents.business.extraction.documents import extract_business

        return extract_business(
            dict(
                material_id=str(material_id),
                type_id=type_id,
                blocks=blocks,
                model_entries=list(model_entries),
                company_name=company_name,
            )
        )
    return extract_fields(
        material_id, type_id, blocks, model_entries=model_entries, company_name=company_name
    )


def extract_fields(material_id, type_id, blocks, *, model_entries, company_name):
    direct = _DIRECT.get(type_id, {})
    subjects, accepted = extraction_labels(type_id)
    local = (
        (index, label, value, quote)
        for index, block in enumerate(blocks)
        for label, value, quote in _pairs(
            block["text"], identity_ocr=type_id == "M05" and block.get("quality") == "ocr"
        )
    )
    entries = []
    for inferred, candidates in ((False, local), (True, model_entries)):
        for index, label, value, quote in candidates:
            if type_id == "M04" and label == "公司名称":
                # The same name appears in the heading and a sentence ending in “。”.
                value = value.rstrip("。；;").removesuffix("章程").strip()
            if label in accepted and _value_ok(direct.get(label, ""), value):
                entries.append((index, label, value, quote, inferred))
    # Fall back to a material-wide context only for an unambiguous singleton.
    subject_names = {
        normalize_name(value): value
        for _, label, value, _, _ in entries
        if label in subjects or type_id == "M03" and label == "名称"
    }
    if (
        company_name
        and type_id in {"M01", "M18", "M69"}
        and normalize_name(company_name) in subject_names
    ):
        roles = {"甲方", "乙方", "购买方", "销售方", "购买方名称", "销售方名称"}
        explicit = {
            normalize_name(value)
            for _, label, value, _, _ in entries
            if label in subjects and label not in roles
        }
        if explicit <= {normalize_name(company_name)}:
            subject_names = {normalize_name(company_name): company_name}
    periods = {value for _, label, value, _, _ in entries if label in _PERIOD_LABELS}
    subject = next(iter(subject_names.values())) if len(subject_names) == 1 else ""
    period = next(iter(periods)) if len(periods) == 1 else ""
    if not re.fullmatch(PERIOD, period):
        period = ""
    result = []
    seen = set()
    for index, label, value, quote, inferred in entries:
        block = blocks[index]
        key = direct.get(label, "")
        if type_id == "M31" and label in {"期限", "利率", "用途", "申请金额", "申请执行利率"}:
            if "申请" not in quote and (
                re.search(r"审批|批准|批复|同意授信", quote)
                or not inferred
                and any("审批" in b["text"] and "申请" not in b["text"] for b in blocks)
            ):
                key = ""
        quality = block.get("quality", "")
        if "\ufffd" in quote or len(subject_names) > 1 or quality == "partial":
            key = ""
        identity = (index, label, value, quote if type_id == "M04" else "")
        if identity in seen:
            continue
        seen.add(identity)
        identifier = str(
            uuid5(
                NAMESPACE_URL,
                f"{material_id}/{type_id}/{index}/{label}/{quote}"
                + (f"/{value}" if inferred else ""),
            )
        )
        result.append(
            {
                "id": identifier,
                "material_id": str(material_id),
                "locator": block["locator"],
                "text": quote,
                "type_id": type_id,
                "field_key": key,
                "value": value,
                "source_field": label,
                "subject": subject,
                "period": period,
                "quality": quality,
                **({"extraction": "model"} if inferred else {}),
                "mixed_subjects": len(subject_names) > 1,
            }
        )
    return result


def _base_key(key):
    return re.sub(r"（(?:本期|上期|上两期)）$", "", key)


def validate_review_value(field_key, value, evidence_ids, evidence):
    key = _base_key(field_key)
    if not _value_ok(key, value) or not evidence_ids:
        return False
    sources = {e["id"]: e for e in evidence}
    items = [sources.get(eid) for eid in evidence_ids]
    if key in FINANCIAL:
        suffix = field_key[len(key) :]
        offset = {"": 0, "（本期）": 0, "（上期）": 1, "（上两期）": 2}.get(suffix)
        periods = _periods(evidence)
        if (
            offset is None
            or offset >= len(periods)
            or any(not item or item.get("period") != periods[offset] for item in items)
        ):
            return False
    return all(e and e.get("field_key") == key and e["value"] == value for e in items)


def _periods(evidence):
    def order(label):
        parts = re.findall(r"[0-9]+", label)
        return tuple(int(n) for n in parts)

    return sorted(
        {e["period"] for e in evidence if e.get("field_key") in FINANCIAL and e.get("period")},
        key=order,
        reverse=True,
    )


def scoped_sources(evidence, company_name):
    company = normalize_name(company_name)
    controllers = {
        normalize_name(e["value"])
        for e in evidence
        if e["field_key"] == "实际控制人" and normalize_name(e.get("subject", "")) == company
    }
    return [
        e
        for e in evidence
        if not e.get("mixed_subjects")
        and normalize_name(e.get("subject", ""))
        in (controllers if e.get("type_id") in PERSONAL else {company})
    ]


def field_candidates(evidence, *, company_name=None):
    if company_name is not None:
        evidence = scoped_sources(evidence, company_name)
    periods = _periods(evidence)
    groups = defaultdict(list)
    for item in evidence:
        key = item["field_key"]
        if not key:
            continue
        if key in FINANCIAL:
            if not item.get("period") or item["period"] not in periods:
                continue
            year_index = periods.index(item["period"])
            if year_index >= 3:
                continue
            key += ("（本期）", "（上期）", "（上两期）")[year_index]
        groups[key].append(item)
    result = []
    for key, sources in groups.items():
        values = list(dict.fromkeys(row["value"] for row in sources))
        value = values[0] if len(values) == 1 else ""
        source = "model" if all(row.get("extraction") == "model" for row in sources) else "evidence"
        result.append(
            {
                "field_key": key,
                "value": value,
                "original_value": value,
                "alternatives": values,
                "evidence_ids": list(dict.fromkeys(e["id"] for e in sources)),
                "confirmed": False,
                "source": source if len(values) == 1 else "conflict",
            }
        )
    return result


def normalize_name(value):
    return "".join(unicodedata.normalize("NFKC", str(value)).split()).casefold()


def assess_case(case, materials, fields):
    from app.agents.due_diligence.nodes.credit_review import evaluate

    return evaluate(case, materials, fields)


def recognized_evidence(materials):
    return [
        {**item, "evidence_id": item["id"], "file_name": material["file_name"]}
        for material in materials
        if material["included"] and material["status"] in {"complete", "review"}
        for item in material["evidence"]
    ]


def review_sources(case, materials, previous):
    evidence = [e for e in recognized_evidence(materials) if e.get("type_id") not in {"M21", "M32"}]
    candidates = field_candidates(evidence, company_name=case["company_name"])
    fields = {f["field_key"]: f for f in candidates}
    check = assess_case(case, materials, fields)
    invalid = {
        x.get("material_id")
        for x in check["issues"]
        if x["code"] in {"SUBJECT_MISMATCH", "SUBJECT_UNVERIFIED"}
    }
    eligible = [
        e
        for e in evidence
        if e["material_id"] not in invalid
        or (
            e["type_id"] in TYPES
            and e["subject"]
            and normalize_name(e["subject"]) == normalize_name(case["company_name"])
        )
    ]
    from .subagents.basic_diligence.graph.graph import BASIC
    from .subagents.basic_diligence.schemas import TYPES as BASIC_TYPES

    incomplete = {
        i.get("material_id")
        for i in check["issues"]
        if i["code"] in {"MATERIAL_UNVERIFIED", "PARTIAL_MATERIAL", "MATERIAL_INCOMPLETE"}
    }
    eligible = [
        e for e in eligible if e["type_id"] not in BASIC_TYPES or e["material_id"] not in incomplete
    ]
    fields = {
        f["field_key"]: f
        for f in field_candidates(
            [e for e in eligible if e["type_id"] not in TYPES], company_name=case["company_name"]
        )
    }
    scoped = {e["id"] for e in scoped_sources(eligible, case["company_name"])}
    result = {
        "subject_key": normalize_name(case["company_name"]),
        "fields": fields,
        "evidence": [{**e, "reviewable": e["id"] in scoped} for e in evidence],
        "issues": check["issues"],
        "overrides": dict(previous.get("overrides", {})),
        "review_history": previous.get("review_history", []),
    }
    result.update(BASIC.invoke({"sources": dict(result=result, previous=previous)})["archive"])
    return result


def finance_inputs(result, materials, previous):
    subject = result["subject_key"]
    prior = (
        previous.get("modules", {}).get("finance", {})
        if previous.get("subject_key") == subject
        else {}
    )
    return dict(
        evidence=[e for e in result["evidence"] if e["type_id"] in TYPES],
        materials=[m for m in materials if m["included"] and m.get("type_id") in TYPES],
        previous={
            "decisions": previous.get("finance_decisions", {}).get(subject, {}),
            "prior": prior,
        },
    )


def reviewed_case_result(case, materials, previous):
    from app.agents.due_diligence.subagents.finance import recalculate_finance

    result = review_sources(case, materials, previous)
    inputs = finance_inputs(result, materials, previous)
    cached = inputs["previous"]["prior"]
    if cached and previous.get("finance_basis") == finance_basis(inputs):
        finance = deepcopy(cached)
    else:
        finance = recalculate_finance(**inputs)
    return summarize(case, result, previous, finance, materials)


def finance_basis(inputs):
    return signature(
        [
            inputs["evidence"],
            inputs["previous"]["decisions"],
            [
                [str(m["id"]), m.get("status"), m.get("error"), m.get("blocks")]
                for m in inputs["materials"]
            ],
        ]
    )


def summarize(case, result, previous, finance, materials, tax=None, flow=None, business=None):
    from app.agents.due_diligence.nodes.analysis import analyze
    from app.agents.due_diligence.subagents.finance.calculations.inputs import project

    from .subagents.bank_flow.nodes.analysis import calculate, inputs

    decisions = previous.get("finance_decisions", {})
    selected = finance["report_scope"]
    result.update(
        format_version=2,
        modules={"finance": finance, "basic_diligence": result.pop("basic_summary")},
        finance_decisions=decisions,
    )
    result["finance_basis"] = finance_basis(finance_inputs(result, materials, previous))
    result["tax_decisions"] = previous.get("tax_decisions", {})
    tax = tax or recalculate_tax(result, materials, previous)
    result["modules"]["tax"] = tax
    current = decisions.get(result["subject_key"], {})
    unbound = current.get("unbound", {})
    projected = dict(current.get("text", {}).get(selected, {}))
    if any(s["periods"] for s in finance["scopes"].values()):
        finance["unbound_edits"] = unbound
    else:
        projected.update(unbound)
    project(finance, result["fields"], projected)
    manual = result["tax_decisions"].get(result["subject_key"], {}).get("manual")
    if manual:
        projected[SLOT] = manual["value"]
        tax["manual_stale"] = manual["version"] != tax["version"]
    bank_inputs = inputs(result, materials, previous)
    flow = flow or calculate(**bank_inputs)
    result["modules"]["bank_flow"] = flow["summary"]
    result["bank_anchor"] = bank_inputs["anchor"]
    result["bank_decisions"] = previous.get("bank_decisions", {})
    projected.update({k: v["value"] for k, v in bank_inputs["decision"].get("manual", {}).items()})
    notes = bank_inputs["decision"].get("notes", {})
    for scope in ("case", selected or "unbound"):
        for key, version in notes.get(scope, {}).items():
            if version != flow["summary"]["version"] and (
                key in projected or key in result["overrides"]
            ):
                flow["summary"]["stale"].append(key)
    from .subagents.business.nodes.analysis import calculate as verify
    from .subagents.business.nodes.analysis import inputs as business_inputs

    business = business or verify(**business_inputs(result, materials, previous, flow))
    result["business_review"] = business
    summary = business["summary"]
    result["modules"]["business"] = summary
    decisions = deepcopy(previous.get("business_decisions", {}))
    result["business_decisions"] = decisions
    state = decisions.get(result["subject_key"], {})
    for edit in business["invalid"]:
        state["allocations"][edit["source_id"]]["invalid"] = True
    for key, edit in state.get("manual", {}).items():
        projected[key] = edit["value"]
        if edit["version"] != summary["version"]:
            summary["stale"].append(key)
    for key, version in state.get("notes", {}).get(selected or "unbound", {}).items():
        if version != summary["version"] and key in projected:
            summary["stale"].append(key)
    result["scope_overrides"] = projected
    result["issues"] = [
        i
        for i in result["issues"]
        if i["code"] != "BALANCE_MISMATCH"
        and not (i["code"] == "FIELD_CONFLICT" and _base_key(i["field_key"]) in FINANCIAL)
    ]
    from .subagents.credit_report.nodes.analysis import recalculate

    recalculate(result, materials, previous, finance, flow)
    return analyze(case, result, previous, flow)
