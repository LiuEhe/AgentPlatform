"""读取平台的 XLSX 预览并按反洗钱口径核对流水。"""

import json
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.agents.anti_money_laundering.config import MAX_LEDGER_ROWS
from app.agents.anti_money_laundering.schemas import (
    AmlScope,
    EvidenceRef,
    Finding,
    FundTotal,
    LedgerIssue,
    LedgerReview,
    Transaction,
)
from app.schemas.conversation_turn import TurnMaterial

REQUIRED = {
    "交易日期", "交易时间", "账号", "资金收付标识", "币种",
    "原币种交易金额", "折人民币交易金额", "账户余额",
}
DIRECTION = {"收": "incoming", "贷": "incoming", "付": "outgoing", "借": "outgoing"}
CELL = re.compile(r"^- ([A-Z]+)([1-9]\d*) (.+)$")
OPENING = re.compile(r"期初余额\s*[:：]?\s*([+-]?\d[\d,]*(?:\.\d+)?)\s*(万?)元")
REFERENCE = re.compile(r"(?:参考号|关联号)\s*[:：]?\s*([A-Za-z0-9_-]+)")
RATE = re.compile(r"\b([A-Z]{3})\s*(?:=\s*)?(\d+(?:\.\d+)?)\s*(?:CNY|·|$)")


def _decode(raw: str):
    # Decode the existing preview protocol, never evaluate a spreadsheet formula.
    if raw.startswith("公式 "):
        raw = raw.rpartition("，缓存 ")[2]
        if raw == "缺少缓存，待核验":
            return None
    return json.loads(raw, parse_float=Decimal)


def _preview(content: str):
    sheets: dict[str, dict[int, dict[str, object]]] = {}
    current = None
    for line in content.splitlines():
        if line.startswith("## 工作表 "):
            current = {}
            name = line.removeprefix("## 工作表 ")
            if name in sheets:
                raise ValueError("工作表名称重复")
            sheets[name] = current
        elif current is not None and (match := CELL.fullmatch(line)):
            column, number, raw = match.groups()
            current.setdefault(int(number), {})[column] = _decode(raw)
    return sheets


def _cents(value: object) -> int:
    if value is None or isinstance(value, bool):
        raise ValueError("必需金额缺失或公式没有缓存")
    amount = Decimal(str(value).replace(",", ""))
    if not amount.is_finite():
        raise ValueError("金额不是有限数值")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _day(value: object) -> date:
    token = str(value)
    if re.fullmatch(r"\d{8}", token):
        token = f"{token[:4]}-{token[4:6]}-{token[6:]}"
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", token):
        raise ValueError("交易日期格式无效")
    return date.fromisoformat(token)


def _clock(value: object) -> time:
    token = str(value)
    if not re.fullmatch(r"\d{2}:\d{2}:\d{2}", token):
        raise ValueError("交易时间格式无效")
    return time.fromisoformat(token)


def customer_key(name: str) -> str:
    normalized = "".join(unicodedata.normalize("NFKC", name).split())
    return normalized.removesuffix("(模拟)").casefold()


def _total_yuan(rows: list[Transaction]) -> str:
    return f"{Decimal(sum(row.cents for row in rows)) / 100:,.2f}"


def infer_ledger_scope(material: TurnMaterial, customer_name: str) -> AmlScope:
    _, _, _, _, columns, data = _transaction_table(material)
    if "账户名称" not in columns:
        raise ValueError("流水缺少账户名称列，无法按客户名称确认主账户")
    names = {customer_key(str(cells.get(columns["账户名称"]) or "")) for _, cells in data}
    if names != {customer_key(customer_name)}:
        raise ValueError("流水户名与填写的客户名称不一致，或包含多个户名")
    accounts = {cells.get(columns["账号"]) for _, cells in data}
    if len(accounts) != 1 or any(not isinstance(account, str) for account in accounts):
        raise ValueError("流水有多个主账户，或账号未以文本保存，请提供单一主账户的流水")
    days = [_day(cells.get(columns["交易日期"])) for _, cells in data]
    return AmlScope(
        account=accounts.pop(), start=min(days), end=max(days),
        timezone="Asia/Shanghai", customer_name=customer_name,
    )


def _source(material: TurnMaterial, location: str, *, row=None, quote="") -> EvidenceRef:
    return EvidenceRef(
        id=f"{material.ref.id}:{location}", source_id=material.ref.id, kind="xlsx",
        location=location, title=material.title, row=row, quote=quote,
    )


def _transaction(values, scope, source):
    account = values["账号"]
    if not isinstance(account, str) or account != scope.account:
        raise ValueError("流水账号无法确认或与调查账号不一致")
    account_name = str(values.get("账户名称") or "").strip()
    if scope.customer_name and customer_key(account_name) != customer_key(scope.customer_name):
        raise ValueError("流水户名与填写的客户名称不一致")
    day = _day(values["交易日期"])
    if not scope.start <= day <= scope.end:
        raise ValueError("流水日期超出调查期间")
    if values["资金收付标识"] not in DIRECTION:
        raise ValueError("资金收付方向无法识别")
    currency = str(values["币种"])
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("币种无法识别")
    original = _cents(values["原币种交易金额"])
    cents = _cents(values["折人民币交易金额"])
    if original < 0 or cents < 0 or (currency == "CNY" and cents != original):
        raise ValueError("原币和人民币金额不一致或出现负交易金额")
    summary = " ".join(str(values.get(key) or "") for key in ("交易摘要", "业务名称", "附言"))
    reference = REFERENCE.search(summary)
    reversal = values.get("冲账标识") == "是" or "冲正" in summary
    kind = "reversal" if reversal else "refund" if "退款" in summary else "ordinary"
    direction = DIRECTION[values["资金收付标识"]]
    counterparty_name = str(values.get("交易对方户名") or "").strip()
    return Transaction(
        source=source, day=day, time=_clock(values["交易时间"]), direction=direction,
        currency=currency, original=f"{Decimal(original) / 100:.2f}", cents=cents,
        balance_cents=_cents(values["账户余额"]), serial=str(values.get("业务流水号") or ""),
        counterparty=str(values.get("交易对方账号（卡号）") or counterparty_name).strip(),
        counterparty_name=counterparty_name, account_name=account_name,
        summary=summary[:300], reference=reference[1] if reference else "",
        payroll="工资" in summary,
        cross_border=currency != "CNY" or values.get("跨境交易标识") == "是",
        proxy_cash_deposit=(
            direction == "incoming" and values.get("现金、转账标识") == "现金"
            and (bool(values.get("代理人姓名"))
                 or values.get("代理交易标识") in ("代理", "代理人", "代办"))
        ),
        payment_wallet=(
            direction == "outgoing" and ("钱包充值" in summary or "备付金账户" in counterparty_name)
        ),
        kind=kind,
    )


def _matches(
    row: Transaction, previous: list[Transaction], refunded: dict[int, tuple[int, Decimal]],
):
    if row.kind == "ordinary" or not row.reference:
        return row
    candidates = [
        item for item in previous
        if item.kind == "ordinary"
        and row.reference in (item.serial, item.reference)
        and row.direction != item.direction
        and row.currency == item.currency
        and row.counterparty == item.counterparty
        and (row.kind != "reversal" or (row.cents == item.cents and row.original == item.original))
        and (
            row.cents + refunded.get(item.source.row, (0, Decimal(0)))[0] <= item.cents
        )
        and (
            Decimal(row.original) + refunded.get(item.source.row, (0, Decimal(0)))[1]
            <= Decimal(item.original)
        )
    ]
    if len(candidates) == 1:
        return row.model_copy(update={"matched_row": candidates[0].source.row})
    return row


def _findings(rows: list[Transaction]) -> tuple[Finding, ...]:
    by_day = defaultdict(list)
    children = []
    for row in rows:
        by_day[row.day].append(row)
        if row.kind != "ordinary" and row.matched_row is None:
            children.append(("退款或冲正缺少可核对的原交易", [row], ""))
        if row.cross_border and row.direction == "incoming" and row.kind == "ordinary":
            children.append(("跨境标记或外币收入需要核对交易背景", [row], "cross_border_or_fx"))
        if row.direction == "incoming" and row.kind == "ordinary" and "报销" in row.summary:
            children.append(("报销入账需要核对凭证", [row], ""))
    for flag, label, code in (
        ("proxy_cash_deposit", "代理现金存入，需核对代理关系及现金来源", "third_party_cash"),
        ("payment_wallet", "资金转向支付备付金或钱包充值，需补查后续去向", "payment_wallet"),
    ):
        matching = [row for row in rows if row.kind == "ordinary" and getattr(row, flag)]
        if matching:
            detail = f"{label}（{len(matching)} 笔，{_total_yuan(matching)} 元）"
            children.append((detail, matching, code))
    for daily in by_day.values():
        incoming: list[Transaction] = []
        parties: set[str] = set()
        hits: dict[str, Transaction] = {}
        for row in daily:
            if not row.counterparty or row.kind != "ordinary":
                continue
            if row.direction == "incoming" and not row.payroll:
                incoming.append(row)
                parties.add(row.counterparty)
            elif (
                row.direction == "outgoing" and len(parties) >= 2
                and row.counterparty not in parties
            ):
                hits.update({item.source.id: item for item in (*incoming, row)})
        if hits:
            observed = list(hits.values())
            received = [row for row in observed if row.direction == "incoming"]
            paid = [row for row in observed if row.direction == "outgoing"]
            minutes = (datetime.combine(paid[0].day, paid[0].time)
                       - datetime.combine(received[0].day, received[0].time)).total_seconds() // 60
            title = (
                f"{daily[0].day} 同日多方入账后向第三方转出"
                f"（入账 {len(received)} 笔，{_total_yuan(received)} 元"
                f"；转出 {len(paid)} 笔，{_total_yuan(paid)} 元"
                f"；首笔入账至首笔转出 {minutes:.0f} 分钟）"
            )
            children.append((title, observed, "rapid_third_party"))
    return tuple(
        Finding(
            id=f"F{index}", text=text, evidence_ids=tuple(row.source.id for row in evidence),
            signal=signal,
        )
        for index, (text, evidence, signal) in enumerate(children, 1)
    )


def _fund_totals(rows: list[Transaction], direction: str) -> tuple[FundTotal, ...]:
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for row in rows:
        if row.direction == direction:
            groups[row.counterparty].append(row)
    totals = []
    for key, group in groups.items():
        names = dict.fromkeys(row.counterparty_name for row in group if row.counterparty_name)
        fallback = f"对手方尾号 {key[-4:]}" if key else "对手方未记载"
        label = " / ".join(names) if names else fallback
        totals.append(FundTotal(
            label=label, cents=sum(row.cents for row in group), count=len(group),
            evidence_ids=tuple(row.source.id for row in group),
        ))
    return tuple(sorted(totals, key=lambda item: (-item.cents, item.label)))


def reconcile_ledger(material: TurnMaterial, scope: AmlScope) -> LedgerReview:
    try:
        return _reconcile(material, scope)
    except (ValueError, InvalidOperation, TypeError) as exc:
        message = str(exc) if type(exc) is ValueError else "流水解析或金额格式无效"
        return LedgerReview(issues=(LedgerIssue(
            message=message, source=_source(material, "工作簿"),
        ),))


def _transaction_table(material: TurnMaterial):
    candidates = []
    for name, rows in _preview(material.content).items():
        for number, cells in rows.items():
            names = [value.strip() for value in cells.values() if isinstance(value, str)]
            if REQUIRED <= set(names):
                candidates.append((name, rows, number, cells, names))
    if len(candidates) != 1:
        raise ValueError("未找到唯一且完整的交易表头")
    sheet, raw_rows, header_row, header, names = candidates[0]
    if any(names.count(key) != 1 for key in REQUIRED):
        raise ValueError("流水表头存在重复必填列")
    columns = {value.strip(): key for key, value in header.items() if isinstance(value, str)}
    data = [(number, cells) for number, cells in raw_rows.items() if number > header_row]
    if not data or len(data) > MAX_LEDGER_ROWS:
        raise ValueError(f"交易流水须有 1 至 {MAX_LEDGER_ROWS} 条")
    return sheet, raw_rows, header_row, header, columns, data


def _reconcile(material: TurnMaterial, scope: AmlScope) -> LedgerReview:
    sheet, raw_rows, header_row, header, columns, data = _transaction_table(material)
    metadata = " ".join(
        str(value) for number, cells in raw_rows.items() if number < header_row
        for value in cells.values()
    )
    opening_match = OPENING.search(metadata)
    if not opening_match:
        raise ValueError("缺少可核验的期初余额")
    opening = _cents(opening_match[1]) * (10000 if opening_match[2] else 1)
    rates = {ccy: Decimal(rate) for ccy, rate in RATE.findall(metadata)}
    rows, issues = [], []
    serials = set()
    for number, cells in data:
        loc = f"{sheet}!A{number}:{list(header)[-1]}{number}"
        values = {name: cells.get(col) for name, col in columns.items()}
        source = _source(material, loc, row=number)
        try:
            row = _transaction(values, scope, source)
            if row.serial and row.serial in serials:
                raise ValueError("业务流水号重复")
            if row.serial:
                serials.add(row.serial)
            if row.currency in rates:
                actual = _cents(Decimal(row.original) * rates[row.currency])
                if actual != row.cents:
                    raise ValueError("折人民币金额与样本汇率不一致")
            quote = f"{row.day} {row.time} {values['资金收付标识']} {row.currency} {row.original}"
            if row.reference:
                quote += f" 参考号 {row.reference}"
            cited = source.model_copy(update={"quote": quote})
            rows.append(row.model_copy(update={"source": cited}))
        except (ValueError, InvalidOperation, TypeError) as exc:
            message = str(exc) if type(exc) is ValueError else "必填交易字段格式无效"
            issues.append(LedgerIssue(message=message, source=source))
    matched: list[Transaction] = []
    refunded: dict[int, tuple[int, Decimal]] = {}
    incoming = outgoing = reversal_net = 0
    balance = opening
    for row in sorted(rows, key=lambda item: (item.day, item.time, item.source.row)):
        row = _matches(row, matched, refunded)
        if row.matched_row is not None:
            paid_cents, paid_original = refunded.get(row.matched_row, (0, Decimal(0)))
            refunded[row.matched_row] = (
                paid_cents + row.cents, paid_original + Decimal(row.original),
            )
        matched.append(row)
        if row.direction == "incoming":
            incoming += row.cents
            delta = row.cents
        else:
            outgoing += row.cents
            delta = -row.cents
        balance += delta
        if balance != row.balance_cents:
            issues.append(LedgerIssue(message="逐笔复算余额与账载余额不符", source=row.source))
        if row.kind == "reversal" and row.matched_row is None:
            reversal_net += delta
    return LedgerReview(
        rows=tuple(matched), issues=tuple(issues), findings=_findings(matched),
        opening_cents=opening, closing_cents=balance, received_cents=incoming,
        paid_cents=outgoing, reversal_net_cents=reversal_net,
        fund_sources=_fund_totals(matched, "incoming"),
        fund_destinations=_fund_totals(matched, "outgoing"),
    )
