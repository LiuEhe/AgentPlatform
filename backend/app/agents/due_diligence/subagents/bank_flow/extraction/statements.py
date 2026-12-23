"""Only recognize transaction rows under an explicit bank header."""

import re
import unicodedata
from datetime import date, time
from decimal import Decimal

from openpyxl.utils.cell import column_index_from_string

from ....extraction.tables import money
from ..schemas import TYPE, stable

HEADERS = {
    "date": "交易日期 交易时间 交易日期时间 交易日 记账日期 记账时间 入账日期 日期",
    "clock": "时间 时分秒",
    "number": "交易流水号 银行流水号 流水号 交易编号 凭证号",
    "subject": "户名 账户名称 本方户名 客户名称 账号名称 账户户名 企业名称 账号户名",
    "account": "账号 账户 本方账号 银行账号 本方卡号 账号/卡号 卡号",
    "other": "对方户名 对手户名 对方名称 对手名称 交易对手 对手方 交易对手名称 对方账户名称",
    "other_account": "对方账号 对手账号 对方账户 对方卡号",
    "credit": "贷方发生额 贷方金额 收入金额 收入 流入 转入金额 贷方 贷记金额",
    "debit": "借方发生额 借方金额 支出金额 支出 流出 转出金额 借方 借记金额",
    "amount": "金额 交易金额 发生额 收支金额",
    "direction": "收支方向 借贷标志 交易方向 借贷标识 收支 收/支 方向 借贷方向",
    "balance": "余额 账户余额 交易余额 交易后余额 账面余额",
    "memo": "摘要 交易摘要 用途 备注 附言 交易用途",
    "bank": "开户行 银行名称 银行 开户银行 开户网点",
    "currency": "币种 货币",
    "kind": "账户性质 账户类型 账户类别",
    "span": "账单期间 对账期间 交易期间 查询期间 起止日期 查询区间 对账单期间",
    "start": "起始日期 开始日期",
    "end": "截止日期 结束日期",
    "opening": "期初余额 上期余额",
    "closing": "期末余额",
    "unit": "单位 金额单位",
}
ALIASES = {label: k for k, names in HEADERS.items() for label in names.split()}
META = {
    "subject",
    "account",
    "bank",
    "kind",
    "currency",
    "unit",
    "opening",
    "closing",
    "span",
    "start",
    "end",
}
DAY = r"(?:\d{4}[-./年]\d{1,2}[-./月]\d{1,2}日?|\d{8})"
BANK = re.compile(
    r"中国工商银行|中国农业银行|中国建设银行|中国银行|交通银行|招商银行|工商银行|农业银行"
)


def has_title(blocks):
    return any(
        re.fullmatch(
            r".{0,18}银行(?:账户|交易|个人|对公)?(?:流水(?:明细)?|对账单|交易明细)(?:表)?",
            line.strip(),
        )
        for b in blocks[:3]
        for line in b["text"].splitlines()[:4]
    )


def day(value):
    if not re.fullmatch(DAY, value):
        raise ValueError
    parsed = (
        date.fromisoformat(value) if value.isdigit() else date(*map(int, re.findall(r"\d+", value)))
    )
    if parsed > date.today() or parsed.year < 1900:
        raise ValueError
    return parsed.isoformat()


def cents(raw):
    value = money(raw)
    if value != value.quantize(Decimal(".01")):
        raise ValueError
    return value.quantize(Decimal(".01"))


def parse(row):
    when = re.fullmatch(rf"({DAY})(?:[ T](\d{{1,2}}:\d\d(?::\d\d)?))?", row.get("date", ""))
    if not when or not row.get("subject") or not row.get("account"):
        raise ValueError
    clock = when[2] or row.get("clock", "")
    if clock:
        clock = time(*map(int, clock.split(":"))).isoformat()
    if row.get("currency", "").upper() not in {"", "CNY", "人民币", "RMB", "人民币元"} or row.get(
        "unit", ""
    ) not in {"", "元", "人民币元"}:
        raise ValueError
    inc, out = (cents(row.get(k) or "0") for k in ("credit", "debit"))
    direction = row.get("direction", "")
    sign = {
        "收入": 1,
        "贷": 1,
        "贷方": 1,
        "转入": 1,
        "入": 1,
        "收": 1,
        "支出": -1,
        "借": -1,
        "借方": -1,
        "转出": -1,
        "出": -1,
        "支": -1,
    }.get(direction)
    raw = row.get("amount", "")
    if direction and not sign:
        raise ValueError
    if inc or out:
        if min(inc, out) < 0 or (inc and out):
            raise ValueError
        value = inc - out
        if raw and (
            abs(cents(raw)) != abs(value) or (raw.startswith(("+", "-")) and cents(raw) != value)
        ):
            raise ValueError
    else:
        value = cents(raw)
        if sign == -1 and not raw.startswith("+"):
            value = -abs(value)
    if not value or (sign and value * sign <= 0):
        raise ValueError
    start, end = row.get("start", ""), row.get("end", "")
    if row.get("span"):
        match = re.fullmatch(rf"自?\s*({DAY})\s*(?:至|到|~|—|-)\s*({DAY})", row["span"])
        if not match:
            raise ValueError
        start, end = match.groups()
    booked = day(when[1])
    if start or end:
        start, end = day(start), day(end)
        if not start <= booked <= end:
            raise ValueError
    return dict(
        date=booked,
        clock=clock,
        amount=format(value, "f"),
        start=start,
        end=end,
        currency="CNY",
        **{
            k: row.get(k, "")
            for k in ("bank", "kind", "number", "other", "other_account", "account", "memo")
        },
        **{k: str(cents(row[k])) if row.get(k) else "" for k in ("balance", "opening", "closing")},
    )


def extract_bank(task):
    mid = task["material_id"]
    rows = []
    sheet = None
    broken = False
    for block in task["blocks"]:
        locator = block["locator"]
        match = re.match(r"(.+)!([A-Z]+)\d+", locator)
        current = match[1] if match else "正文"
        first = column_index_from_string(match[2]) if match else 1
        if current != sheet:
            sheet, meta, header = current, {}, {}
        if block.get("quality") == "partial":
            broken = True
            header = {}
            continue
        for index, original in enumerate(block["text"].splitlines(), 1):
            line = unicodedata.normalize("NFKC", original).strip(" ")
            if not line:
                continue
            place = locator if match else f"{locator} 行 {index}"
            cells = [c.strip() for c in re.split(r"\t| {2,}", line)]
            if (
                len(cells) == 1
                and " " in line
                and ":" not in line
                and ("日期" in line or "交易时间" in line)
            ):
                cells = line.split()
            if len(cells) == 1 and header and re.match(DAY, line):
                tokens = line.split()
                if len(tokens) == len(header):
                    cells = tokens
            names = [ALIASES.get(re.sub(r"\(元\)$", "", c.replace(" ", ""))) for c in cells]
            if "date" in names and set(names) & {"amount", "credit", "debit"}:
                if "交易日期" in cells and "交易时间" in cells:
                    names[cells.index("交易时间")] = "clock"
                header = {first + i: k for i, k in enumerate(names) if k}
                labels = [k for k in header.values() if k != "memo"]
                if len(set(labels)) != len(labels):
                    broken = True
                    block.setdefault("bank_errors", []).append(place + " 表头列重复")
                continue
            if cells[0] in {"小计", "合计", "总计", "本页合计"}:
                continue
            if len(cells) == 2 and names[0] in META:
                meta[names[0]] = cells[1]
                continue
            if ":" in line and not re.match(DAY, cells[0]):
                pairs = list(
                    re.finditer(
                        r"(?:^|[\s,;])("
                        + "|".join(re.escape(k) for k, v in ALIASES.items() if v in META)
                        + r")\s*:\s*",
                        line,
                    )
                )
                if pairs:
                    for j, m in enumerate(pairs):
                        meta[ALIASES[m[1]]] = line[
                            m.end() : pairs[j + 1].start() if j + 1 < len(pairs) else None
                        ].strip()
                    continue
            if "银行" in line and has_title([{"text": line}]):
                if bank := BANK.search(line):
                    meta["bank"] = bank[0]
                continue
            if not header and not any(re.match(DAY, c) for c in cells):
                if bank := BANK.search(line):
                    meta["bank"] = bank[0]
                continue
            row = dict(meta)
            for i, val in enumerate(cells):
                if key := header.get(first + i):
                    row[key] = (row.get(key, "") + " " + val).strip() if key == "memo" else val
            try:
                detail = parse(row)
            except (ValueError, TypeError, OverflowError):
                broken = True
                block.setdefault("bank_errors", []).append(
                    place + " 户名、账号、日期、方向、币种或金额需核对"
                )
                continue
            owner = row["subject"]
            rows.append(
                dict(
                    id=stable(mid, place, owner, detail),
                    material_id=mid,
                    type_id=TYPE,
                    locator=place,
                    text=original,
                    source_field="流入" if Decimal(detail["amount"]) > 0 else "流出",
                    field_key="",
                    subject=owner,
                    value=detail["amount"] + "元",
                    quality=block.get("quality", ""),
                    period=detail["date"][:7],
                    detail=detail,
                )
            )
    if broken:
        for row in rows:
            row["incomplete"] = True
    return rows
