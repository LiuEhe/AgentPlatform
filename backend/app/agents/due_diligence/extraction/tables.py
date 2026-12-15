"""Read every transaction/invoice row. A broken table is never silently totalled."""

import re
from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from openpyxl.utils.cell import column_index_from_string

from app.agents.due_diligence.credit import normalize_name

HEADERS = {
    "date": "交易日期 交易时间 记账日期 日期 开票日期",
    "number": "交易流水号 流水号 交易编号 发票号码 发票号",
    "subject": "户名 账户名称 本方户名 客户名称 账号名称",
    "account": "账号 账户 本方账号 银行账号",
    "other": "对方户名 对手户名 对方名称 对手名称 交易对手 对手方 交易对手名称",
    "other_account": "对方账号 对手账号",
    "credit": "贷方发生额 贷方金额 收入金额 收入 流入 转入金额",
    "debit": "借方发生额 借方金额 支出金额 支出 流出 转出金额",
    "balance": "余额 账户余额 交易余额",
    "memo": "摘要 交易摘要 用途 备注",
    "seller": "销售方名称 销方名称 销售方 销方",
    "buyer": "购买方名称 购方名称 购买方 购方",
    "status": "发票状态 状态",
    "amount": "金额 不含税金额 金额合计 交易金额",
    "direction": "收支方向 借贷标志 交易方向",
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


def read_detail(row, bank, name, account):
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
    if bank:
        owner = row.get("subject") or name
        account = row.get("account") or account
        if not owner or not account:
            raise ValueError
        if row.get("credit") or row.get("debit"):
            inc, out = money(row.get("credit") or "0"), money(row.get("debit") or "0")
            if (inc and out) or min(inc, out) < 0:
                raise ValueError
            value = inc - out
        else:
            value = money(row.get("amount"))
            direction = row.get("direction", "")
            if direction in {"支出", "借", "借方", "转出"}:
                value = -abs(value)
            elif direction not in {"收入", "贷", "贷方", "转入"} or value < 0:
                raise ValueError
        if not value:
            raise ValueError
        return owner, dict(
            base,
            amount=str(value),
            account=account,
            other=row.get("other", ""),
            other_account=row.get("other_account", ""),
            memo=row.get("memo", ""),
            balance=str(money(row["balance"])) if row.get("balance") else "",
        )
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
    if kind not in {"M11", "M18", "M69"}:
        return []
    bank = kind == "M11"
    rows, headers, name, account, sheet = [], {}, "", "", ""
    bad = False
    for block in blocks:
        locator = block["locator"]
        match = re.match(r"(.+)!([A-Z]+)\d+", locator)
        current = match[1] if match else "正文"
        if sheet != current:
            sheet, headers, name, account = current, {}, "", ""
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
                if meta[1] in {"账号", "本方账号"}:
                    account = meta[2]
                elif meta[1] in {"单位", "币种"}:
                    bad |= meta[2] not in {"元", "人民币元", "人民币", "CNY"}
                else:
                    name = meta[2]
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
            if not bank and "作废" in row.get("status", ""):
                continue
            try:
                owner, detail = read_detail(row, bank, name, account)
            except (ValueError, TypeError, OverflowError):
                bad = True
                continue
            if not bank:
                parties = [
                    normalize_name(detail[k]) == normalize_name(company)
                    for k in ("seller", "buyer")
                ]
                if sum(parties) != 1:
                    bad = True
                    continue
                owner = company
                detail.update(
                    category="销项" if parties[0] else "进项",
                    other=detail["buyer" if parties[0] else "seller"],
                )
            if normalize_name(owner) != normalize_name(company):
                bad = True
                continue
            place = locator if match else f"{locator} 行 {pos}"
            eid = str(uuid5(NAMESPACE_URL, f"{mid}/{place}/{line}"))
            rows.append(
                dict(
                    id=eid,
                    material_id=str(mid),
                    type_id=kind,
                    locator=place,
                    text=line,
                    source_field="流入"
                    if bank and Decimal(detail["amount"]) > 0
                    else "流出"
                    if bank
                    else "金额",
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
