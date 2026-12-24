import re
from collections import defaultdict

from ..schemas import TYPES, day, key, norm

TITLE = re.compile(
    r"(?:个人|企业|公司|法人)?(?:信用|征信)(?:信息)?报告|中国人民银行征信中心|信贷交易信息|相关还款责任|贷记卡账户|征信查询|征信授权"
)
AUTH = re.compile(
    r"征信.{0,12}(?:授权书|告知书|授权材料)|(?:信用报告|信用信息).{0,10}授权书|授权查询.{0,10}征信"
)
ALIASES = {
    "被查询企业名称": "名称",
    "主体名称": "名称",
    "企业名称": "名称",
    "借款人名称": "名称",
    "被查询者姓名": "姓名",
    "被查询人姓名": "姓名",
    "被查询主体": "名称",
    "授权人或被查询主体": "名称",
    "授权人": "名称",
    "姓名": "姓名",
    "统一社会信用代码": "证件",
    "证件号码或统一社会信用代码": "证件",
    "证件号码": "证件",
    "身份证号": "证件",
    "身份证号码": "证件",
    "证件号": "证件",
    "报告日期": "出具日",
    "报告时间": "出具日",
    "出具日期": "出具日",
    "报告出具日": "出具日",
    "报告编号": "编号",
    "替代报告编号": "更正",
    "原报告编号": "更正",
    "数据截至日": "截至日",
    "数据截止日期": "截至日",
    "数据截至日期": "截至日",
    "信息报告日期": "截至日",
    "截至日期": "截至日",
    "贷款余额": "余额",
    "借款余额": "余额",
    "本金余额": "余额",
    "融资余额": "汇总余额",
    "贷款余额合计": "汇总余额",
    "余额合计": "汇总余额",
    "借款本金合计": "汇总余额",
    "授信总额": "授信合计",
    "授信协议金额": "额度",
    "授信金额": "额度",
    "信用额度": "额度",
    "授信额度": "额度",
    "已用额度": "已用",
    "已使用额度": "已用",
    "授信机构": "机构",
    "发放机构": "机构",
    "贷款机构": "机构",
    "发卡机构": "机构",
    "管理机构": "机构",
    "业务类别": "业务",
    "业务种类": "业务",
    "贷款类型": "业务",
    "账户类型": "业务",
    "账户状态": "状态",
    "五级分类": "分类",
    "到期日期": "到期日",
    "贷款发放日期": "发放日",
    "开户日期": "发放日",
    "担保方式": "担保方式",
    "账号": "账户",
    "贷款账号": "账户",
    "账户标识": "账户",
    "账户编号": "账户",
    "账户号码": "账户",
    "借据编号": "账户",
    "借据号": "账户",
    "协议编号": "额度组",
    "授信协议编号": "额度组",
    "共享额度编号": "额度组",
    "当前逾期金额": "当前逾期",
    "逾期金额": "逾期",
    "历史逾期次数": "历史逾期",
    "逾期次数": "历史逾期",
    "还款月份": "月份",
    "还款状态": "还款状态",
    "本月应还款": "应还",
    "本月实还款": "实还",
    "担保金额": "担保金额",
    "担保余额": "担保余额",
    "被担保人": "被担保人",
    "查询机构": "查询机构",
    "查询日期": "查询日",
    "查询原因": "查询原因",
    "特殊交易": "特殊交易",
    "征信结论": "结论",
    "异议说明": "异议",
    "还款本金": "本金",
    "还款利息": "利息",
    "交易流水号": "流水号",
    "交易日期": "交易日期",
    "费用": "费用",
    "币种": "币种",
    "金额单位": "单位",
    "单位": "单位",
    "签署日期": "签署日期",
    "有效期": "有效期",
    "被授权查询机构": "被授权查询机构",
    "查询用途": "查询用途",
    "查询范围": "查询范围",
}
for name in list(ALIASES.values()):
    ALIASES.setdefault(name, name)
LABEL = "|".join(sorted(ALIASES, key=len, reverse=True))
PAIR = re.compile(r"(?<![\u4e00-\u9fa5])(" + LABEL + r")\s*[:：]\s*")
META = {
    "名称",
    "姓名",
    "证件",
    "出具日",
    "编号",
    "更正",
    "截至日",
    "单位",
    "币种",
    "有效期",
    "查询用途",
    "查询范围",
    "被授权查询机构",
    "签署日期",
}


def pairs(line):
    marks = list(PAIR.finditer(line))
    if not marks:
        # OCR sometimes replaces the header separator with whitespace.
        field, *value = line.strip().split(maxsplit=1) or [""]
        if value and ALIASES.get(field) in META and value[0] not in ALIASES:
            yield ALIASES[field], value[0][:240]
        return
    for i, m in enumerate(marks):
        value = line[m.end() : marks[i + 1].start() if i + 1 < len(marks) else len(line)].strip(
            " |,，;；\t"
        )
        if value:
            yield ALIASES[m[1]], value[:240]


def detect(kind, blocks, filename=""):
    text = "\n".join(b.get("text", "") for b in blocks)
    compact = norm(text) + "\n" + norm(filename)
    if AUTH.search(compact) or kind == "M32":
        return "M32"
    if (
        kind == "M21"
        or TITLE.search(compact)
        or re.search("征信|个人信用报告|企业信用报告", norm(filename))
        or re.search("报告编号.{0,150}(报告时间|报告日期|出具日期)|五级分类|当前逾期金额", compact)
    ):
        return "M21"
    return kind


def page_blocks(blocks):
    """Group OCR lines for model inference without changing stored locators."""
    pages = []
    for b in blocks:
        loc, marker, _ = b.get("locator", "").partition(" OCR 行 ")
        if (
            marker
            and pages
            and pages[-1]["locator"] == loc
            and b.get("quality") == pages[-1].get("quality")
        ):
            pages[-1]["text"] += "\n" + b["text"]
        else:
            pages.append({**b, "locator": loc})
    return pages


def header(mid, kind, blocks):
    if kind not in TYPES:
        return []
    fields = defaultdict(set)
    text = "\n".join(b.get("text", "") for b in blocks)
    lines = text.splitlines()
    for index, line in enumerate(lines):
        field = ALIASES.get(line.strip().rstrip(":：").strip())
        if field in META and index + 1 < len(lines):
            next_value = lines[index + 1].strip()
            if next_value and next_value not in ALIASES and not PAIR.search(next_value):
                fields[field].add(next_value[:240])
        for k, v in pairs(line):
            if k in META:
                fields[k].add(v)

    def one(k):
        values = fields[k]
        return next(iter(values)) if len(values) == 1 else ""

    person = bool(
        re.search(r"个人(?:信用|征信)", norm(text))
        or one("姓名")
        or re.fullmatch(r"\d{17}[\dXx]", one("证件"))
    )
    names = fields["姓名"] | fields["名称"]
    name = next(iter(names)) if len(names) == 1 else ""
    issued = day(one("出具日").split(" ")[0])
    mixed = (
        len(names) > 1
        or ("企业信用报告" in norm(text) and "个人信用报告" in norm(text))
        or any(len(fields[k]) > 1 for k in ["编号", "证件", "出具日"])
        or (kind == "M32" and bool(fields["出具日"] or fields["编号"]))
    )
    pages = re.findall(r"第\s*(\d+)\s*页.{0,8}共\s*(\d+)\s*页", text)
    missing = set()
    if pages:
        missing = set(range(1, min(1000, max(int(n) for _, n in pages)) + 1)) - {
            int(i) for i, _ in pages
        }
    warnings = []
    if missing:
        warnings.append("缺少页码 " + ", ".join(map(str, sorted(missing))))
    if len(fields["截至日"]) > 1:
        warnings.append("不同账户数据截至日不一致")
    if mixed:
        warnings.append("混合主体或版本，请拆分后重传")
    if any(b.get("quality") == "partial" for b in blocks):
        warnings.append("存在未读取页，请核对原件")
    rid = key(mid, kind, text)
    header = dict(
        schema_version=1,
        id=rid,
        material_id=str(mid),
        name=name,
        person=person,
        identity=norm(one("证件")),
        issued=issued,
        as_of=day(one("截至日")),
        number=one("编号"),
        replaces=one("更正") if re.search("更正|替代", text) else "",
        mixed=mixed,
        warnings=warnings,
        unit=one("单位"),
        currency=one("币种"),
        multiple_dates=len(fields["截至日"]) > 1,
        authorization={
            k: one(k) for k in ["有效期", "查询用途", "查询范围", "被授权查询机构", "签署日期"]
        },
    )
    return [
        dict(
            id=rid,
            type_id=kind,
            material_id=str(mid),
            field_key="",
            subject="",
            source_field="征信材料",
            value="",
            text="",
            locator="",
            period="",
            credit=header,
        )
    ]


def documents(materials):
    for m in materials:
        if not m.get("included", True) or m.get("type_id") not in TYPES:
            continue
        for e in m.get("evidence", []):
            if e.get("credit", {}).get("schema_version") == 1:
                yield m, e["credit"]


def rows(blocks, rid):
    """Preserve source row boundaries. Never carry an account number into another row."""
    for idx, b in enumerate(page_blocks(blocks)):
        columns = []
        if b.get("quality") == "partial":
            continue
        lines = b.get("text", "").splitlines()
        skip = 0
        for li, line in enumerate(lines):
            if li < skip:
                continue
            parts = [x.strip() for x in re.split(r"\s*[|｜\t]\s*|\s{2,}", line.strip().strip("|"))]
            if len(parts) > 1 and sum(p in ALIASES for p in parts) >= 2:
                columns = [ALIASES.get(p) for p in parts]
                continue
            values = dict(pairs(line))
            # Continue a labelled account only within this block, stopping at any
            # repeated field, heading or independent transaction.
            if "账户" in values and not ({"月份", "流水号", "查询日"} & values.keys()):
                for pos in range(li + 1, min(len(lines), li + 15)):
                    extra = dict(pairs(lines[pos]))
                    allowed = {
                        "机构",
                        "业务",
                        "余额",
                        "额度",
                        "已用",
                        "状态",
                        "分类",
                        "当前逾期",
                        "到期日",
                        "发放日",
                        "担保方式",
                        "额度组",
                    }
                    if not extra or not extra.keys() <= allowed or extra.keys() & values.keys():
                        break
                    values.update(extra)
                    skip = pos + 1
            if not values and columns and len(columns) == len(parts):
                values = {k: v for k, v in zip(columns, parts, strict=True) if k and v}
            if not values:
                continue
            yield dict(
                id=key(rid, idx, li),
                locator=b.get("locator", "") + " · 行 " + str(li + 1),
                values=values,
            )
