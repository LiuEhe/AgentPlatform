"""Read complete local rows. A model can locate a quoted value, never supply a new one."""

import re
from collections import defaultdict
from datetime import date
from uuid import NAMESPACE_URL, uuid5

from openpyxl.utils.cell import column_index_from_string, get_column_letter

from ...contracts import MaterialTask
from ..schemas import DISCLOSURES, FINANCIAL, MONEY, PERIOD, STATEMENTS, TYPES, statement_for

SUBJECTS = {"企业名称", "编制单位", "申请人名称", "公司名称", "被审计单位", "借款人名称"}
DATES = {"报表期间", "会计期间", "报告期间", "审计期间", "截止日期"}
ALIASES = {
    "负债和所有者权益总计": "负债和所有者权益合计",
    "股东权益合计": "所有者权益合计",
    "所有者权益（或股东权益）合计": "所有者权益合计",
    "资产合计": "资产总计",
    "税金及附加": "营业税金及附加",
    "销售费用": "营业费用",
    "利息费用": "利息支出",
    "现金净增加额": "现金及现金等价物净增加额",
    "汇率影响": "汇率变动对现金及现金等价物的影响",
    **{
        f"{kind}活动现金流量净额": f"{kind}活动产生的现金流量净额"
        for kind in "经营 投资 筹资".split()
    },
}
SHEET = re.compile(r"(.+)!([A-Z]+)(\d+)(?::([A-Z]+)\3)?$")
SCOPE = re.compile("合并|母公司|单体|个别")
TITLE = re.compile(
    "资产负债表|利润表|损益表|现金流量表|财务报表附注|"
    "Balance Sheet|Income Statement|Cash Flow Statement",
    re.I,
)
ENGLISH = {
    "balance sheet": "资产负债表",
    "income statement": "利润表",
    "cash flow statement": "现金流量表",
    "损益表": "利润表",
}


def period(raw, base=""):
    raw = raw.strip().replace("年度", "年")
    if m := re.fullmatch(r"(\d{4})年0?1(?:月)?[-至—](\d{1,2})月", raw):
        if 1 <= int(m[2]) <= 12:
            return m[1] if int(m[2]) == 12 else f"{m[1]}年{int(m[2])}月累计"
    if m := re.fullmatch(r"(\d{4})年0?([1-9]|1[0-2])月(累计)?", raw):
        return f"{m[1]}年{int(m[2])}月" + (m[3] or "")
    if re.fullmatch(PERIOD, raw):
        return raw.removesuffix("年")
    if m := re.fullmatch(r"(\d{4})[年-](\d{1,2})[月-](\d{1,2})日?", raw):
        try:
            date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return ""
        return m[1] if (m[2], m[3]) == ("12", "31") else f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}"
    if base.isdigit():
        if raw in {"期末余额", "期末数", "本期金额", "本期数", "本年金额", "本年累计金额"}:
            return base
        if raw in {"年初余额", "期初余额", "期初数", "上期金额", "上期数", "上年金额"}:
            return str(int(base) - 1)
    return ""


def amount(raw, unit):
    value = raw.strip().replace("−", "-")
    if re.fullmatch(r"[-(（]?\d{1,3}(,\d{3})+(\.\d+)?[)）]?(万元|元)?", value):
        value = value.replace(",", "")
    value = re.sub(r"^[（(]([\d.]+)[）)](.*)$", r"-\1\2", value)
    if not value.endswith("元"):
        value += unit
    return value if re.fullmatch(MONEY, value) else ""


def label_of(raw):
    name = re.sub(r"^(?:[一二三四五六七八九十]+、)?(?:(?:加|减|其中)[：:])?", "", raw).strip()
    name = re.sub(r"[（(]亏损.*$", "", name)
    return ALIASES.get(name, name)


def heading(ctx, text):
    title = TITLE.search(text)
    scopes = set(SCOPE.findall(text))
    if not title and not scopes:
        return
    if scopes:
        scope = next(iter(scopes)) if len(scopes) == 1 else "待核实"
        scope = "单体" if scope == "个别" else scope
        if scope != ctx["scope"]:
            ctx.update(scope=scope, columns={})
    if title:
        kind = ENGLISH.get(title[0].lower(), title[0])
        if kind != ctx["table"]:
            ctx.update(table=kind, columns={})
        if match := re.search(r"(?:19|20)\d\d年度?", text):
            ctx["period"] = period(match[0])
    if "未经审计" in text or "未审计" in text:
        ctx["excluded"] = True
    elif "经审计" in text:
        ctx["excluded"] = False
        ctx["explicit_audit"] = True


def lines(text):
    # A spreadsheet header often contains the company, date and unit in separate cells.
    for raw in re.split(r"[\n；;]", text):
        if re.match(r"^\s*(编制单位|企业名称|被审计单位|报表期间|报表口径|单位)[：:]", raw):
            yield from re.split(r"(?:\t+| {2,}| (?=(?:单位|币种|金额单位)[：:]))", raw)
        else:
            yield raw


def extract_statements(task: MaterialTask):
    mid, kind = task["material_id"], task["type_id"]
    if kind not in TYPES:
        return []
    entries = defaultdict(list)
    for i, key, value, quote in task["model_entries"]:
        entries[i].append((key, value, quote))
    result = {}
    sheet = None
    audit_period = ""
    audit_subject = ""
    audit_scopes = set()

    def record(key, value, locator, quote, when="", raw="", model=False):
        statement = statement_for(key)
        valid = bool(
            statement
            and when
            and ctx["subject"]
            and ctx["scope"] != "待核实"
            and ctx["currency"].upper() in {"元", "人民币", "人民币元", "CNY", "RMB"}
            and (kind != "M22" or statement == "现金流量表")
            and (kind != "M15" or key == "利息支出")
            and (kind != "M40" or ctx["table"] == statement)
            and (ctx["table"] not in STATEMENTS or ctx["table"] == statement)
        )
        audited = (
            valid
            and kind == "M40"
            and (bool(audit_subject or audit_period or audit_scopes) or ctx["explicit_audit"])
            and not ctx["excluded"]
            and (not audit_scopes or ctx["scope"] in audit_scopes)
            and (not audit_period or audit_period == when)
            and (not audit_subject or audit_subject == ctx["subject"])
        )
        if kind == "M40" and (
            audit_scopes
            and ctx["scope"] not in audit_scopes
            or audit_period
            and audit_period != when
            or audit_subject
            and audit_subject != ctx["subject"]
        ):
            valid = False
        identity = f"{mid}/{kind}/{locator}/{ctx['scope']}/{when}/{key}/{value}"
        eid = str(uuid5(NAMESPACE_URL, identity))
        result.setdefault(
            eid,
            dict(
                id=eid,
                material_id=mid,
                type_id=kind,
                locator=locator,
                text=quote[:1200],
                field_key=key if valid else "",
                source_field=key,
                value=value,
                period=when or ctx["period"],
                subject=ctx["subject"],
                scope=ctx["scope"],
                statement=statement,
                quality=block.get("quality", ""),
                method=block.get("method", "local"),
                mixed_subjects=False,
                currency=ctx["currency"],
                audited=audited,
                raw=raw or value,
                restated=ctx["restated"],
                extraction="model" if model else "local",
            ),
        )

    for index, block in enumerate(task["blocks"]):
        location = block["locator"]
        match = SHEET.fullmatch(location)
        current = match[1] if match else ""
        if current != sheet or block.get("quality") == "partial":
            ctx = dict(
                subject="",
                unit="",
                currency="人民币",
                columns={},
                scope="未标明",
                period="",
                table="",
                excluded=False,
                explicit_audit=False,
                restated=False,
            )
            sheet = current
            heading(ctx, sheet)
        if block.get("quality") == "partial":
            continue
        first = column_index_from_string(match[2]) if match else 1
        for row, line in enumerate(lines(block["text"]), 1):
            line = line.strip(" \r")
            if not line or "\ufffd" in line:
                continue
            loc = location if match else f"{location} 行 {row}"
            cells = [c.strip() for c in re.split(r"\t| {2,}", line)]
            if (
                len(cells) > 512
                or match
                and len(cells) > 1
                and len(cells) != column_index_from_string(match[4] or match[2]) - first + 1
            ):
                continue
            if len(cells) == 1 and ctx["columns"] and not match:
                spaced = re.split(r"\s+", line)
                if len(spaced) == len(ctx["columns"]) and label_of(spaced[0]) in FINANCIAL:
                    cells = spaced
            if len(cells) == 1 and re.match(r"^(项目|报表项目|科目|科目名称) ", line):
                cells = line.split()
            pair = len(cells) == 1 and re.fullmatch(r"(.{1,40}?)[：:]\s*(.+)", line)
            key, value = (
                (pair[1].strip(), pair[2].strip())
                if pair
                else (cells[0], cells[1] if len(cells) > 1 else "")
            )
            if key in SUBJECTS:
                if ctx["subject"] and value != ctx["subject"]:
                    ctx.update(columns={}, period="", scope="未标明", table="", unit="")
                ctx["subject"] = value
                if key == "被审计单位":
                    audit_subject = value
                record(key, value, loc, line)
                continue
            if key == "审计范围":
                audit_scopes.update("单体" if x == "个别" else x for x in SCOPE.findall(value))
            if key in DATES:
                ctx.update(period=period(value), columns={})
                if key == "审计期间":
                    audit_period = ctx["period"]
            elif key in {"币种", "货币单位"}:
                ctx["currency"] = value
            elif key in {"单位", "金额单位"}:
                ctx["unit"] = value.removeprefix("人民币").strip()
            elif key in {"报表口径", "报表名称", "审计范围"} or (
                TITLE.search(line) and len(line) < 70 and not pair
            ):
                heading(ctx, value if key == "报表口径" else line)
                if key == "报表口径" and not SCOPE.search(value):
                    ctx.update(scope="未标明" if value == "未标明" else "待核实", columns={})
            elif len(cells) == 1 and period(line):
                ctx.update(period=period(line), columns={})
            if (
                kind == "M40"
                and not pair
                and (opinion := re.fullmatch("无保留意见|保留意见|否定意见|无法表示意见", line))
            ):
                record("审计意见", opinion[0], loc, line)
            if key in DISCLOSURES and value:
                record(key, value, loc, line)
            if key in {"项目", "报表项目", "科目", "科目名称", "资产", "负债和所有者权益"}:
                ctx["columns"] = {
                    first + i: (
                        period(re.sub("[（(]重述后[）)]", "", c), ctx["period"]),
                        "重述后" in c,
                    )
                    for i, c in enumerate(cells)
                }
                continue
            if not pair and ctx["columns"] and len(cells) > 1:
                label = ""
                for offset, cell in enumerate(cells):
                    col = first + offset
                    when, restated = ctx["columns"].get(col, ("", False))
                    if label_of(cell) in FINANCIAL:
                        label = label_of(cell)
                    elif not when and cell and col > first and not cell.isdigit():
                        label = ""
                    elif when and label and (v := amount(cell, ctx["unit"])):
                        ctx["restated"] = restated
                        place = (
                            f"{sheet}!{get_column_letter(col)}{match[3]}"
                            if match
                            else f"{loc} 列 {col}"
                        )
                        record(label, v, place, line, when, cell)
                        ctx["restated"] = False
                continue
            if label_of(key) in FINANCIAL and (v := amount(value, ctx["unit"])):
                record(label_of(key), v, loc, line, ctx["period"], value)
                continue
            for label, num, quote in entries[index]:
                if quote not in line or num not in quote or label not in quote:
                    continue
                if label in SUBJECTS and not ctx["subject"]:
                    ctx["subject"] = num
                elif label in DATES and not ctx["period"]:
                    ctx["period"] = period(num)
                elif label in DISCLOSURES:
                    record(label, num, loc, quote, model=True)
                elif (
                    label in FINANCIAL
                    and (v := amount(num, ctx["unit"]))
                    and len(re.findall(r"\d[\d,.]*", line)) == 1
                ):
                    record(label, v, loc, quote, ctx["period"], num, True)
    return list(result.values())
