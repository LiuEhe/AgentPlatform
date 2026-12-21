"""授信材料分类、可定位事实和模板字段候选。目录取自参考提交 2eae2bf。"""

import json
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from openpyxl.utils.cell import column_index_from_string, get_column_letter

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
    "M67",
    "M68",
    "M69",
    "M01",
    "M06",
    "M02",
    "M11",
    "M18",
    "M10",
    "M21",
    "M07",
    "M39",
    "M51",
)
PROFIT_ITEMS = frozenset(
    {
        "营业收入",
        "营业成本",
        "营业税金及附加",
        "主营业务利润",
        "营业费用",
        "管理费用",
        "财务费用",
        "营业利润",
        "营业外收入",
        "营业外支出",
        "利润总额",
        "所得税费用",
        "净利润",
    }
)
FINANCIAL = PROFIT_ITEMS | frozenset(
    {
        "应收票据",
        "预付账款",
        "其他应收款",
        "其他流动资产",
        "长期股权投资",
        "固定资产",
        "在建工程",
        "工程物资",
        "固定资产清理",
        "无形资产",
        "长期待摊费用",
        "累计摊销",
        "递延所得税资产",
        "应付工资",
        "预收款项",
        "应付票据",
        "应交税费",
        "应付利息",
        "其他应付款",
        "其他流动负债",
        "股本",
        "资本公积",
        "盈余公积",
        "未分配利润",
        "资产总计",
        "负债合计",
        "所有者权益合计",
        "负债和所有者权益合计",
        "流动资产合计",
        "流动负债合计",
        "货币资金",
        "应收账款",
        "存货",
        "短期借款",
        "应付账款",
        "长期借款",
        "经营活动产生的现金流量净额",
    }
)
MONEY = r"(-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,4})?)(万元|元)"
PERIOD = (
    r"(?:19|20)[0-9]{2}(?:年(?:0?[1-9]|1[0-2])月(?:累计)?|年(?:第?[1-4]季度(?:累计)?)?"
    r"|-(?:0[1-9]|1[0-2]))?"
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
        "股东名称": "主要股东",
        "出资比例": "股权比例",
        "实际控制人": "实际控制人",
        "法定代表人": "法人代表",
        "住所": "经营地址",
        "经营范围": "经营范围",
    },
    "M05": {"证件号码": "身份证号", "公民身份号码": "身份证号"},
    "M07": {"建筑面积": "建筑面积", "租赁期限": "租期", "用地面积": "用地面积"},
    "M21": {
        "征信结论": "借款人征信情况及不良记录",
        "借款人征信情况及不良记录": "借款人征信情况及不良记录",
        "五级分类": "借款人征信情况及不良记录",
        "账户状态": "借款人征信情况及不良记录",
        "逾期次数": "借款人征信情况及不良记录",
        "逾期金额": "借款人征信情况及不良记录",
    },
    "M31": {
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
    "M39": {key: key for key in FINANCIAL},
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


def _financial_rows(blocks):
    """Maintain columns inside each page, never infer across unrelated pages."""
    for block in blocks:
        if block.get("quality") == "partial":
            continue
        if re.match(r".+![A-Z]+\d+", block["locator"]):
            yield block
            continue
        for number, line in enumerate(block["text"].splitlines(), 1):
            cells = re.split(r"\t| {2,}", line)
            if len(cells) > 512:
                continue
            page = block["locator"]
            yield {
                **block,
                "text": "\t".join(cells),
                "page": page,
                "locator": f"{page}!A{number}:{get_column_letter(len(cells))}{number}",
            }


def _table_financial(material_id, blocks):
    """Match explicit period columns to cells in the same worksheet and currency context."""
    sheet_context = {}
    for block in _financial_rows(blocks):
        match = re.fullmatch(r"(.+)!([A-Z]+)([0-9]+)(?::([A-Z]+)\3)?", block["locator"])
        if not match:
            continue
        sheet, start, row, end = match.groups()
        context = sheet_context.setdefault(sheet, {"periods": {}, "unit": "", "subject": ""})
        for key, value, _ in _pairs(block["text"]):
            if key == "单位":
                context["unit"] = value if value in {"万元", "元"} else ""
            if key in _SUBJECT_LABELS:
                if value != context["subject"]:
                    context.update(subject=value, periods={}, unit="")
        cells = [v.strip() for v in block["text"].split("\t")]
        first = column_index_from_string(start)
        if len(cells) != column_index_from_string(end or start) - first + 1:
            continue
        if cells[0] in {"项目", "报表项目", "科目", "科目名称"}:
            context["periods"] = {
                first + i: p for i, p in enumerate(cells[1:], 1) if re.fullmatch(PERIOD, p)
            }
        subject = re.sub(r"^(?:[一二三四五六]、|[加减][：:])", "", cells[0]).strip()
        if subject == "负债和所有者权益总计":
            subject = "负债和所有者权益合计"
        if subject not in FINANCIAL or not context["unit"] or not context["subject"]:
            continue
        for offset, amount in enumerate(cells[1:], 1):
            column = first + offset
            value = amount + context["unit"]
            period = context["periods"].get(column)
            if not period or not _value_ok(subject, value):
                continue
            locator = (
                f"{sheet} 行 {row} 列 {column}"
                if "page" in block
                else f"{sheet}!{get_column_letter(column)}{row}"
            )
            identifier = str(uuid5(NAMESPACE_URL, f"{material_id}/M39/{locator}/{period}/{value}"))
            yield {
                "id": identifier,
                "material_id": str(material_id),
                "locator": locator,
                "text": block["text"],
                "type_id": "M39",
                "source_field": cells[0],
                "field_key": subject,
                "value": value,
                "period": period,
                "subject": context["subject"],
                "quality": block.get("quality", ""),
                "mixed_subjects": False,
            }


def extraction_labels(type_id, *, for_model=False):
    row = _CATALOG.get(type_id, _CATALOG["M99"])
    subjects = set(row["subjects"]) | _SUBJECT_LABELS
    if for_model and type_id == "M04":
        return subjects, set(row["fields"]) | {"实际控制人"}
    accepted = set(row["fields"]) | _DIRECT.get(type_id, {}).keys() | subjects | _PERIOD_LABELS
    return subjects, accepted


def extract_evidence(material_id, type_id, blocks, *, model_entries=(), company_name=""):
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
    result = list(_table_financial(material_id, blocks)) if type_id == "M39" else []
    seen = set()
    for index, label, value, quote, inferred in entries:
        block = blocks[index]
        key = direct.get(label, "")
        if type_id == "M39" and not period:
            key = ""
        if type_id == "M31" and label in {"期限", "利率", "用途", "申请金额", "申请执行利率"}:
            if "申请" not in quote and (
                re.search(r"审批|批准|批复|同意授信", quote)
                or not inferred
                and any("审批" in b["text"] and "申请" not in b["text"] for b in blocks)
            ):
                key = ""
        if type_id == "M21" and any("授权书" in b["text"] for b in blocks):
            key = ""
        quality = block.get("quality", "")
        if "\ufffd" in quote or len(subject_names) > 1 or quality == "partial":
            key = ""
        identity = (index, label, value)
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
    if type_id == "M39":
        scopes = {e["value"] for e in result if e["source_field"] == "报表口径"}
        currencies = {e["value"] for e in result if e["source_field"] == "币种"}
        for e in result:
            if e["field_key"] in FINANCIAL:
                e["scope"] = next(iter(scopes), "未标明")
                if len(scopes) > 1 or currencies - {"元", "人民币", "人民币元", "CNY", "RMB"}:
                    e["field_key"] = ""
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


def reviewed_case_result(case, materials, previous):
    from app.agents.due_diligence.nodes.analysis import analyze

    evidence = recognized_evidence(materials)
    candidates = field_candidates(evidence, company_name=case["company_name"])
    fields = {f["field_key"]: f for f in candidates}
    check = assess_case(case, materials, fields)
    invalid = {
        x.get("material_id")
        for x in check["issues"]
        if x["code"] in {"SUBJECT_MISMATCH", "SUBJECT_UNVERIFIED"}
    }
    eligible = [e for e in evidence if e["material_id"] not in invalid]
    fields = {
        f["field_key"]: f for f in field_candidates(eligible, company_name=case["company_name"])
    }
    scoped = {e["id"] for e in scoped_sources(eligible, case["company_name"])}
    result = {
        "fields": fields,
        "evidence": [{**e, "reviewable": e["id"] in scoped} for e in evidence],
        "issues": check["issues"],
        "overrides": dict(previous.get("overrides", {})),
    }
    return analyze(case, result, previous)
