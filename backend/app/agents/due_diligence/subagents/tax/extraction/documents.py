"""Extract only amounts whose label and column are anchored to the same source."""

import re
import unicodedata
from collections import defaultdict
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from ...contracts import MaterialTask
from ..schemas import CIT, COMMON, FIELDS, RECEIPT, VAT, money
from .periods import DAY, day, display, period

KEYS = {
    "纳税人名称": "name",
    "纳税人": "name",
    "企业名称": "name",
    "公司名称": "name",
    "单位名称": "name",
    "纳税人识别号": "tax_id",
    "统一社会信用代码": "tax_id",
    "税号": "tax_id",
    "纳税人识别号(统一社会信用代码)": "tax_id",
    "所属期": "period",
    "所属时期": "period",
    "税款所属期": "period",
    "税款所属时间": "period",
    "税款所属时期": "period",
    "申报期间": "period",
    "申报所属期": "period",
    "税款所属年度": "period",
    "所属年度": "period",
    "税种": "kind",
    "税目": "item",
    "品目名称": "item",
    "品目": "item",
    "入(退)库日期": "date",
    "入库日期": "date",
    "退库日期": "date",
    "入库(退库)日期": "date",
    "入(退)库时间": "date",
    "凭证行号": "line_no",
    "原凭证行号": "line_no",
    "征收项目": "kind",
    "征收品目": "item",
    "税款所属期起": "from",
    "税款所属期止": "until",
    "缴款日期": "paid",
    "缴税日期": "paid",
    "征收方式": "collection",
    "缴款类型": "collection",
    "入退库日期": "date",
    "原凭证号": "number",
    "凭证号": "number",
    "完税凭证号": "number",
    "税票号码": "number",
    "实缴(退)金额": "amount",
    "实缴金额": "amount",
    "实缴税额": "amount",
    "缴纳金额": "amount",
    "退税金额": "amount",
    "退库金额": "amount",
    "金额单位": "unit",
    "单位": "unit",
    "币种": "currency",
    "申报日期": "filed",
    "申报表类型": "form",
    "申报类型": "mode",
    "证明期间": "coverage",
    "入库期间": "coverage",
    "查询期间": "coverage",
}
ALIASES = {
    "销售额合计": "销售额",
    "应税销售额": "适用税率计税销售额",
    "未开具发票": "未开票销售额",
    "应征增值税不含税销售额": "适用税率计税销售额",
    "按适用税率计税销售额": "适用税率计税销售额",
    "进项税额转出额": "进项税额转出",
    "本期已缴税额": "已缴税额",
    "本期应补(退)税额": "应补退税额",
    "本期应补退税额": "应补退税额",
    "本期应补(退)税额合计": "应补退税额",
    "本年累计已预缴所得税额": "预缴税额",
    "应纳所得税额减免额": "减免所得税额",
    "实际已预缴所得税额": "预缴税额",
    "本年累计实际已缴纳所得税额": "预缴税额",
    "应纳所得税额": "应纳税额",
    "适用税率": "税率",
    "所得税税率": "税率",
    "税率(%)": "税率",
    "本年应补(退)所得税额": "应补退税额",
    "本期应补(退)所得税额": "应补退税额",
    "应补(退)税额": "应补退税额",
}
HEADER = re.compile(
    r"(" + "|".join(re.escape(k) for k in sorted(KEYS, key=len, reverse=True)) + r")\s*[:：]"
)
FILING = re.compile(r"增值税(?:及附加税费)?(?:纳税)?申报表|企业所得税.{0,16}申报表|A[12]00000")


def clean(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def title_type(blocks):
    """Use an unambiguous document title when a classification model is unavailable."""
    for block in blocks[:4]:
        for line in block["text"].splitlines()[:8]:
            title = clean(line)
            if len(title) > 65:
                continue
            if re.fullmatch(r"(?:中华人民共和国)?(?:税收)?完税证明(?:\(.+式\))?", title):
                return "M10"
            if (
                FILING.match(title)
                or title.startswith("中华人民共和国企业所得税")
                and "申报表" in title
            ):
                return "M38"
    return ""


def amount(raw, unit):
    raw = clean(raw).replace("−", "-").replace("￥", "").replace("¥", "")
    m = re.fullmatch(
        r"(-?|\()(\d{1,15}|\d{1,3}(?:,\d{3}){1,4})(\.\d{1,2})?(\)?)(万元|千元|元)?", raw
    )
    if not m or (m[1] == "(") != bool(m[4]):
        return None
    factor = {"元": 1, "万元": 10000, "千元": 1000}.get(m[5] or unit)
    if not factor:
        return None
    value = Decimal(m[2].replace(",", "") + (m[3] or "")) * factor
    return -value if m[1] else value


def label(raw):
    name = re.sub(
        r"^(?:[一二三四五六七八九十]+、|[0-9]+[.、])?(?:其中|加|减)?[:：]?", "", clean(raw)
    )
    name = re.sub(r"[（(]填写.*|[（(]亏损.*|[（(]元[）)]$", "", name)
    return ALIASES.get(name, name)


def extract_tax(task: MaterialTask):
    receipt = task["type_id"] == "M10"
    mid = task["material_id"]
    entries = defaultdict(list)
    for i, k, v, q in task["model_entries"]:
        entries[i].append((clean(k), clean(v), clean(q)))
    ctx = {}
    rows = []
    header = []
    sheet = None
    form_no = 0

    def reset():
        nonlocal header, form_no
        ctx.clear()
        ctx.update(unit="元", form=RECEIPT if receipt else "", currency="人民币")
        header = []
        form_no += 1

    def set_meta(k, v):
        nonlocal form_no
        key = KEYS[k]
        if key in ("name", "tax_id") and ctx.get(key) and ctx[key] != v:
            reset()
        if key == "period" and ctx.get(key) != v:
            form_no += 1
        if key == "unit":
            v = v.removeprefix("人民币").split("(")[0]
        if key == "tax_id":
            v = v.upper()
        if key == "date":
            ctx["refund"] = k == "退库日期"
        ctx[key] = v

    def next_payment():
        for old in ("number", "date", "paid", "refund", "item", "line_no", "collection"):
            ctx.pop(old, None)

    def emit(data, key, raw, where, source, basis="本期", refund=False):
        unit = "%" if key == "税率" else "元"
        if unit == "%":
            rate = re.fullmatch(r"(\d{1,3}(?:\.\d{1,2})?)%", clean(raw))
            value = Decimal(rate[1]) if rate and Decimal(rate[1]) <= 100 else None
        else:
            value = amount(raw, data["unit"])
        if value is None or data["currency"].upper() not in {
            "元",
            "人民币",
            "人民币元",
            "CNY",
            "RMB",
            "CNY元",
        }:
            if raw and raw not in {"-", "—"}:
                block["tax_incomplete"] = True
            return
        start, end = period(data.get("period", ""))
        if data.get("from") or data.get("until"):
            start, end = day(data.get("from", "")), day(data.get("until", ""))
            if not start or not end or start > end:
                start = end = ""
        frequency = ""
        if start and end:
            duration = int(end[5:7]) - int(start[5:7])
            if duration == 2 and int(end[5:7]) % 3 == 0 and start[:4] == end[:4]:
                frequency = "季度"
            elif start[:7] == end[:7]:
                frequency = "月度"
        if basis == "累计" and end:
            start = end[:4] + "-01-01"
        form = data["form"]
        if (not receipt and (not form or not start)) or (receipt and not data.get("kind")):
            block["tax_incomplete"] = True
            return
        name = data.get("name", "")
        tax_id = data.get("tax_id", "")
        if not name:
            block["tax_incomplete"] = True
            return
        if receipt:
            key = data["kind"]
            if key in {"合计", "总计", "小计"}:
                return
            if re.search("代扣|代收|代缴", data.get("collection", "") + data.get("item", "")):
                key += "（代扣代缴）"
            if refund or data.get("refund"):
                value = -abs(value)
            form = RECEIPT
        row = dict(
            form=form,
            kind=key,
            amount=money(value),
            unit=unit,
            basis=basis,
            start=start,
            end=end,
            tax_id=tax_id,
            number=data.get("number", ""),
            item=data.get("item", ""),
            line_no=data.get("line_no", ""),
            frequency=frequency,
            paid=day(data.get("paid", "")),
            booked=day(data.get("date", "")),
            filed=day(data.get("filed", "")),
            coverage=period(data.get("coverage", "")),
            corrected="更正" in data.get("mode", ""),
            form_id=f"{mid}/{form_no}",
            raw=raw,
        )
        ident = str(
            uuid5(
                NAMESPACE_URL, f"{mid}/{where}/{key}/{basis}/{value}/{start}/{end}/{name}/{tax_id}"
            )
        )
        rows.append(
            dict(
                id=ident,
                material_id=mid,
                type_id=task["type_id"],
                field_key="",
                source_field="实缴(退)金额" if receipt else key,
                value=money(value) + unit,
                subject=name,
                period=display(start, end),
                locator=where,
                text=source[:1200],
                method=block.get("method", "local"),
                quality=block.get("quality", ""),
                mixed_subjects=False,
                tax=row,
            )
        )

    for index, block in enumerate(task["blocks"]):
        location = block["locator"]
        current = location.rsplit("!", 1)[0] if "!" in location else ""
        if sheet != current or block.get("quality") == "partial":
            sheet = current
            reset()
            if block.get("quality") == "partial":
                continue
            if FILING.search(clean(sheet)):
                ctx["form"] = sheet
        for no, original in enumerate(re.split(r"[\n；;]", block["text"]), 1):
            line = unicodedata.normalize("NFKC", original).strip(" \r")
            if not line:
                continue
            compact = clean(line)
            loc = location if current else f"{location} 行 {no}"
            if (
                not receipt
                and (FILING.search(compact) or compact in ("增值税", "企业所得税"))
                and ":" not in line
                and len(compact) <= 70
            ):
                if ctx["form"]:
                    reset()
                ctx["form"] = compact
                if "更正" in compact:
                    ctx["mode"] = "更正"
                continue
            if receipt and "完税证明" in compact and ":" not in line and ctx.get("name"):
                reset()
                continue
            cells = [
                clean(c) for c in (line.split("\t") if "\t" in line else re.split(r"\s+", line))
            ]
            if any(KEYS.get(c) == "kind" for c in cells) and any(
                KEYS.get(c) == "amount" for c in cells
            ):
                header = cells
                continue
            if not receipt and any(
                c
                in (
                    "本期数",
                    "本月数",
                    "本年累计",
                    "本年累计数",
                    "本期金额",
                    "本年累计金额",
                    "金额",
                )
                for c in cells
            ):
                header = cells
                continue
            if receipt and header and len(cells) == len(header) and ":" not in line:
                if any(c in {"合计", "总计", "小计"} for c in cells):
                    continue
                data = dict(ctx)
                for col, cell in zip(header, cells, strict=True):
                    if col in KEYS:
                        data[KEYS[col]] = cell
                if not data.get("amount") and data.get("kind"):
                    block["tax_incomplete"] = True
                if data.get("amount"):
                    emit(
                        data,
                        "",
                        data["amount"],
                        loc,
                        original,
                        refund="退库日期" in header or "退税金额" in header or "退库金额" in header,
                    )
                continue
            matches = list(HEADER.finditer(line))
            if matches:
                for j, m in enumerate(matches):
                    v = clean(
                        line[m.end() : matches[j + 1].start() if j + 1 < len(matches) else None]
                    )
                    if not v:
                        continue
                    if KEYS[m[1]] == "amount" and receipt:
                        emit(ctx, "", v, loc, original, refund=m[1] in ("退税金额", "退库金额"))
                        next_payment()
                    else:
                        set_meta(m[1], v)
                continue
            if len(cells) == 2 and cells[0] in KEYS:
                if receipt and KEYS[cells[0]] == "amount":
                    emit(ctx, "", cells[1], loc, original, refund=cells[0] == "退税金额")
                    next_payment()
                else:
                    set_meta(*cells)
                continue
            if receipt:
                # Text PDFs often collapse the cells of a receipt to single spaces.
                match = re.fullmatch(
                    rf"(\S+)\s+(\S+)\s+(?:(\S+)\s+)?({DAY}\s*(?:至|~|—|-)\s*{DAY})\s+({DAY})\s+(\S+)",
                    line,
                )
                if match:
                    number, kind, item, span, booked, raw = match.groups()
                    emit(
                        dict(
                            ctx,
                            number=number,
                            kind=kind,
                            item=item or "",
                            period=clean(span),
                            date=booked,
                        ),
                        "",
                        raw,
                        loc,
                        original,
                    )
                elif header and re.search(r"\d+\.\d{2}", compact) and "合计" not in compact:
                    block["tax_incomplete"] = True
                continue
            form = ctx.get("form", "")
            cat = (
                CIT if CIT in form or re.search("A[12]00000", form) else VAT if VAT in form else ""
            )
            if not cat:
                continue
            allowed = FIELDS[cat] + COMMON
            if ":" in line and "\t" not in line:
                a, _, v = compact.rpartition(":")
                cells = [a, v]
            # A form can place the line number before the item, or before the amount.
            column = 1 if len(cells) > 2 and cells[0].isdigit() else 0
            if header and len(cells) == len(header) and "项目" in header:
                column = header.index("项目")
            name = label(cells[column])
            if name in allowed:
                if header and len(cells) == len(header):
                    for ix, col in enumerate(header):
                        if "累计" in col or col in ("本期数", "本月数", "本期金额", "金额"):
                            emit(
                                ctx,
                                name,
                                cells[ix],
                                loc + f" 列 {ix + 1}",
                                original,
                                "累计" if "累计" in col else "本期",
                            )
                elif len(cells) == 2 and not header:
                    emit(ctx, name, cells[1], loc, original)
                elif len(cells) == 3 and (column == 1 or cells[1].isdigit()) and not header:
                    emit(ctx, name, cells[2], loc, original)
                elif any(c for c in cells[column + 1 :]):
                    block["tax_incomplete"] = True
                continue
            for key, value, quote in entries[index]:
                if (
                    key in allowed
                    and quote in compact
                    and key in quote
                    and re.findall(r"-?\d[\d,.]*", compact) == [value]
                    and not header
                    and not re.search("累计|其中|附列", compact)
                ):
                    emit(ctx, key, value, loc, original)
    return rows
