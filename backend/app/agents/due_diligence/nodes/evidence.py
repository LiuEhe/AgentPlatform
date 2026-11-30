"""逐项校验候选引用及其可量化依据。"""

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal

from app.agents.due_diligence.graph.state import DueDiligenceState
from app.agents.due_diligence.nodes.materials import compact
from app.agents.due_diligence.schemas import CandidateFact, Evidence, Segment, date_in

_NUMBER = re.compile(r"(?<![\w.])(?:[-−]?\d[\d,]*(?:\.\d+)?|\(\d[\d,]*(?:\.\d+)?\))(?![\w.])")
_METRICS = {
    "revenue": r"营业收入|net sales|total revenue|group revenue",
    "cash_flow": (
        r"经营活动产生的现金流量净额|经营现金流|cash (?:from|generated from|flow from) operat"
    ),
    "spot_revenue": r"spot revenue|现货收入|industrial consumables.{0,35}spot",
    "carrier_expense": r"carrier\s*&\s*freight|承运|运费",
    "carrier_accrual": r"carrier\s*&\s*freight|carrier invoice|承运|运费",
}
_CURRENCIES = {
    "CNY": r"人民币|RMB|CNY|¥|元",
    "GBP": r"£|GBP|英镑",
    "USD": r"USD|美元|US\$",
    "EUR": r"EUR|欧元|€",
}
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _numbers(text: str) -> list[Decimal]:
    return [
        Decimal(match.replace(",", "").replace("−", "-").replace("(", "-").replace(")", ""))
        for match in _NUMBER.findall(text)
    ]


def _valid_period(period: str, text: str) -> bool:
    if not re.fullmatch(r"20\d{2}(?:-(?:0[1-9]|1[0-2]))?", period):
        return False
    year, _, month = period.partition("-")
    if not month:
        return bool(re.search(rf"(?<!\d){year}(?!\d)|\bFY\s*{year[2:]}\b", text, re.I))
    label = _MONTHS[int(month) - 1]
    return bool(
        re.search(
            rf"{year}\s*[-年/]\s*0?{int(month)}(?:月|\b)"
            rf"|\b{label}[a-z]*[- /](?:{year}|{year[2:]})\b",
            text,
            re.I,
        )
    )


def _cell_value(quote: str, locator: str) -> str:
    if not re.fullmatch(r"[A-Z]{1,3}[1-9]\d*", locator):
        return ""
    value = next(
        (
            line.split(maxsplit=2)[2]
            for line in quote.splitlines()
            if line.startswith(f"- {locator} ")
        ),
        "",
    )
    if value.startswith("公式 "):
        return value.partition("，缓存 ")[2]
    return value


def _same_row(quote: str, locator: str) -> str:
    row = re.search(r"\d+$", locator)
    if row is None:
        return ""
    pattern = re.compile(rf"^- [A-Z]{{1,3}}{row[0]} ")
    return "\n".join(line for line in quote.splitlines() if pattern.match(line))


def _amount_for_year(fact: CandidateFact, quote: str, text: str) -> bool:
    """同比表有多年度表头时，按原列序校验每个年度对应的值。"""
    if len(fact.period) != 4:
        return True
    rows = [line for line in quote.splitlines() if re.search(_METRICS[fact.metric], line, re.I)]
    if len(rows) != 1:
        return False
    row = rows[0]
    if text.count(row) != 1:
        return False
    values = _numbers(re.sub(r"[-−]?\d+(?:\.\d+)?\s*%", "", row))
    for line in reversed(text.split(row, 1)[0].splitlines()):
        years = _years(line)
        if len(years) < 2 or len(set(years)) != len(years) or len(years) > len(values):
            continue
        return fact.period in years and values[years.index(fact.period)] == fact.amount
    return len(values) == 1


def _years(text: str) -> list[str]:
    text = re.sub(r"(?<!\d)20\d{2}[-/]\d{1,2}[-/]\d{1,2}(?!\d)", "", text)
    values = re.findall(r"(?<![\w.,])(20\d{2})(?![\w.,])|\bFY\s*(20\d{2}|\d{2})\b", text, re.I)
    return [
        value if len(value) == 4 else f"20{value}"
        for first, second in values
        if (value := first or second)
    ]


def _sheet_period_matches(fact: CandidateFact, text: str, row: str) -> bool:
    cell = re.fullmatch(r"([A-Z]{1,3})([1-9]\d*)", fact.locator)
    if not cell:
        return False
    if len(fact.period) == 7:
        lines = [*row.splitlines(), *text.splitlines()[:12]]
        context = "\n".join(
            line for line in lines if not re.search(r"\b20\d{2}-\d{2}-\d{2}\b", line)
        )
        return _valid_period(fact.period, context)
    column, number = cell.groups()
    headers = []
    for match in re.finditer(r'^- ([A-Z]{1,3})(\d+) "([^"\n]+)"', text, re.M):
        name, row_number, label = match.groups()
        if int(row_number) < int(number) and (years := _years(label)):
            headers.append((name, years))
    local = [years for name, years in headers if name == column]
    if local:
        return local[-1] == [fact.period]
    return {year for _, years in headers for year in years} | set(_years(row)) == {fact.period}


def validate_findings(
    candidates: Sequence[CandidateFact],
    segments: Mapping[str, Segment],
) -> tuple[Evidence, ...]:
    accepted = {}
    for fact in candidates:
        source = segments.get(fact.segment_id)
        if source is None or source.ocr or compact(fact.quote) not in compact(source.text):
            continue
        pdf_page = re.match(r"第 (\d+) 页", source.location)
        metric_text = fact.quote if pdf_page else _same_row(fact.quote, fact.locator)
        value = fact.quote if pdf_page else _cell_value(metric_text, fact.locator)
        spot_row = (
            pdf_page
            and fact.metric == "spot_revenue"
            and re.search(r"industrial consumables", metric_text, re.I)
            and re.search(
                r"contract[^\n]*spot[^\n]*online", source.text.split(metric_text, 1)[0], re.I
            )
            and len(amounts := _numbers(metric_text)) >= 2
            and amounts[1] == fact.amount
        )
        if (
            pdf_page
            and fact.locator != pdf_page[1]
            or fact.amount not in _numbers(value)
            or "缺少缓存" in value
            or not (spot_row or re.search(_METRICS[fact.metric], metric_text, re.I))
            or not _valid_period(fact.period, source.text)
            or not re.search(_CURRENCIES[fact.currency], source.text, re.I)
            or pdf_page
            and not _amount_for_year(fact, fact.quote, source.text)
            or not pdf_page
            and not _sheet_period_matches(fact, source.text, metric_text)
            or fact.posted_on is not None
            and not date_in(fact.posted_on, metric_text)
            or fact.metric == "carrier_accrual"
            and (not fact.posted_on or not re.search(r"accrual|补提|计提", metric_text, re.I))
        ):
            continue
        unit_hint = re.search(
            r"千元|千英镑|['’]000|\bthousand\b|万元|百万元|\bmillion\b", source.text, re.I
        )
        if unit_hint:
            unit = {"万元": 10000, "百万元": 1000000, "million": 1000000}.get(
                unit_hint[0].lower(), 1000
            )
            if fact.unit != unit:
                continue
        elif fact.unit != 1:
            continue
        location = source.location if pdf_page else f"{source.location}!{fact.locator}"
        key = (source.material_id, location, fact.metric, fact.period, fact.amount)
        accepted[key] = Evidence(fact=fact, material_id=source.material_id, location=location)
    return tuple(accepted.values())


def verify_evidence(state: DueDiligenceState) -> DueDiligenceState:
    segments = {segment.id: segment for segment in state["segments"]}
    candidates = [
        fact
        for fact in state["candidates"]
        if fact.posted_on is None or fact.posted_on <= state["request"].as_of
    ]
    disclosures = {}
    for item in state["disclosure_candidates"]:
        segment = segments.get(item.segment_id)
        if (
            segment
            and not segment.ocr
            and segment.material_id not in state["superseded"]
            and state["headers"][segment.material_id].role == "disclosure"
            and compact(item.quote) in compact(segment.text)
        ):
            disclosures[(segment.material_id, compact(item.quote))] = item
    return {
        "verified": validate_findings(candidates, segments),
        "disclosures": tuple(disclosures.values()),
    }
