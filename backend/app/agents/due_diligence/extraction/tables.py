"""Read every invoice row. A broken table is never silently totalled."""

import re
from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from openpyxl.utils.cell import column_index_from_string

HEADERS = {
    "date": "日期 开票日期",
    "number": "发票号码 发票号",
    "seller": "销售方名称 销方名称 销售方 销方",
    "buyer": "购买方名称 购方名称 购买方 购方",
    "status": "发票状态 状态",
    "amount": "金额 不含税金额 金额合计 交易金额",
    "tax": "税额 税额合计",
    "gross": "价税合计 含税金额",
    "currency": "币种 货币",
}
ALIASES = {label: key for key, names in HEADERS.items() for label in names.split()}


def money(raw):
    if not raw or not re.fullmatch(
        r"[+-]?(?:\d{1,15}|\d{1,3}(?:,\d{3}){1,4})(?:\.\d{1,4})?元?", raw
    ):
        raise ValueError
    return Decimal(raw.removesuffix("元").replace(",", ""))


def read_detail(row):
    raw = (
        row.get("date", "")
        .split(" ")[0]
        .replace("/", "-")
        .replace("年", "-")
        .replace("月", "-")
        .rstrip("日")
    )
    day = date(*map(int, raw.split("-")))
    if day > date.today() or row.get("currency", "") not in {
        "",
        "CNY",
        "人民币",
        "RMB",
        "人民币元",
    }:
        raise ValueError
    base = {"date": day.isoformat(), "number": row.get("number", "")}
    if not base["number"] or not row.get("seller") or not row.get("buyer"):
        raise ValueError
    tax = money(row["tax"]) if row.get("tax") else None
    if row.get("amount"):
        value = money(row["amount"])
        if row.get("gross") and tax is not None and value + tax != money(row["gross"]):
            raise ValueError
    elif tax is not None:
        value = money(row.get("gross")) - tax
    else:
        raise ValueError
    status = row.get("status", "")
    if re.search("已红冲|全额红冲|作废", status):
        raise ValueError
    if status and not re.fullmatch("正常|有效|正数发票|蓝字|红字|红冲|红字发票", status):
        raise ValueError
    if status.startswith("红"):
        value = -abs(value)
        if tax is not None:
            tax = -abs(tax)
    return "", dict(
        base,
        amount=str(value),
        seller=row["seller"],
        buyer=row["buyer"],
        status=status,
        tax=str(tax) if tax is not None else "",
        gross=str(value + tax) if tax is not None else "",
    )


def table_evidence(mid, kind, blocks, company):
    from app.agents.due_diligence.credit import normalize_name

    if kind not in {"M18", "M69"}:
        return []
    rows, headers, sheet = [], {}, ""
    bad = False
    for block in blocks:
        locator = block["locator"]
        match = re.match(r"(.+)!([A-Z]+)\d+", locator)
        current = match[1] if match else "正文"
        if sheet != current:
            sheet, headers = current, {}
        start = column_index_from_string(match[2]) if match else 1
        if block.get("quality") == "partial":
            bad = True
            continue
        for pos, line in enumerate(block["text"].splitlines(), 1):
            cells = [c.strip() for c in re.split(r"\t| {2,}", line)]
            if not any(cells):
                continue
            meta = re.fullmatch(
                r"(企业名称|户名|账户名称|账号|本方账号|编制单位|单位|币种)[:：\t]\s*(.+)", line
            )
            if meta and line.count("\t") <= 1 and "交易日期" not in line:
                if meta[1] in {"单位", "币种"}:
                    bad |= meta[2] not in {"元", "人民币元", "人民币", "CNY"}
                continue
            columns = {
                start + i: ALIASES.get(re.sub(r"[（(]元[）)]$", "", c)) for i, c in enumerate(cells)
            }
            if "date" in columns.values() and len(cells) > 1:
                headers = {i: k for i, k in columns.items() if k}
                if len(set(headers.values())) != len(headers):
                    bad = True
                continue
            if not headers:
                if len(cells) > 2 and any(re.match(r"20\d\d[-/年]", c) for c in cells):
                    bad = True
                continue
            if cells[0] in {"合计", "小计", "总计"}:
                continue
            row = {headers[start + j]: val for j, val in enumerate(cells) if start + j in headers}
            if "作废" in row.get("status", ""):
                continue
            try:
                _, detail = read_detail(row)
            except (ValueError, TypeError, OverflowError):
                bad = True
                continue
            parties = [
                normalize_name(detail[k]) == normalize_name(company) for k in ("seller", "buyer")
            ]
            if sum(parties) != 1:
                bad = True
                continue
            owner = company
            detail.update(
                category="销项" if parties[0] else "进项",
                other=detail["buyer" if parties[0] else "seller"],
            )
            place = locator if match else f"{locator} 行 {pos}"
            eid = str(uuid5(NAMESPACE_URL, f"{mid}/{place}/{line}"))
            rows.append(
                dict(
                    id=eid,
                    material_id=str(mid),
                    type_id=kind,
                    locator=place,
                    text=line,
                    source_field="金额",
                    field_key="",
                    subject=owner,
                    value=detail["amount"] + "元",
                    quality=block.get("quality", ""),
                    period=detail["date"][:7],
                    detail=detail,
                )
            )
    if bad:
        for row in rows:
            row["incomplete"] = True
        if not rows:
            for block in blocks:
                if "\t" in block["text"]:
                    block["quality"] = "partial"
                    break
    return rows
