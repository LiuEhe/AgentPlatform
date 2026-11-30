"""尽调专属输入、证据和底稿结果。"""

import re
import unicodedata
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, StringConstraints, model_validator

from app.schemas.conversation_turn import InternalModel, MaterialReference, NonblankOutput

MaterialCategory = Literal["public", "synthetic", "public_or_synthetic"]
MaterialRole = Literal[
    "financial_statement", "monthly_report", "working_export", "ledger", "disclosure", "other"
]
Metric = Literal["revenue", "cash_flow", "spot_revenue", "carrier_expense", "carrier_accrual"]
RequiredText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
]
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def normalize_identity(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def date_in(value: date, text: str) -> bool:
    for year, month, day in re.findall(
        r"(?<!\d)(\d{4})[年/.-]\s*(\d{1,2})[月/.-]\s*(\d{1,2})(?!\d)", text
    ):
        if tuple(map(int, (year, month, day))) == (value.year, value.month, value.day):
            return True
    month = _MONTHS[value.month - 1]
    return bool(re.search(rf"\b0?{value.day}\s+{month}[a-z]*\s+{value.year}\b", text, re.I))


class InvestigationScope(InternalModel):
    entity: RequiredText
    identifier: RequiredText | None = None
    jurisdiction: RequiredText
    purpose: RequiredText
    as_of: date
    timezone: RequiredText

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        if not any(char.isalnum() for char in self.entity):
            raise ValueError("企业法定名称无效")
        if self.identifier and not any(char.isalnum() for char in self.identifier):
            raise ValueError("企业标识无效")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("无法识别调查时区") from exc
        return self


class DueDiligenceArguments(InternalModel):
    entity: str | None = None
    identifier: str | None = None
    jurisdiction: str | None = None
    purpose: str | None = None
    as_of: date | None = None
    timezone: str | None = None
    available_dates: dict[str, date] = Field(default_factory=dict)


class PendingDueDiligence(InternalModel):
    arguments: DueDiligenceArguments = Field(default_factory=DueDiligenceArguments)
    refs: tuple[MaterialReference, ...] = ()
    category: MaterialCategory | None = None
    confirmed_entity: bool = False
    confirmed_available_dates: dict[str, date] = Field(default_factory=dict)


class PreparedDueDiligence(InternalModel):
    scope: InvestigationScope
    refs: tuple[MaterialReference, ...]
    category: MaterialCategory
    confirmed_entity: bool
    available_dates: dict[str, date] = Field(default_factory=dict)


class DueDiligenceAction(InternalModel):
    pending: PendingDueDiligence | None = None
    prepared: PreparedDueDiligence | None = None
    question: str | None = None


class DueDiligenceMaterial(InternalModel):
    id: RequiredText
    title: RequiredText
    content: Annotated[str, StringConstraints(min_length=1)]
    category: MaterialCategory
    confirmed_available_on: date | None = None
    confirmed_entity: bool = False


class DueDiligenceInput(InvestigationScope):
    materials: tuple[DueDiligenceMaterial, ...] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_materials(self) -> Self:
        if len({item.id for item in self.materials}) != len(self.materials):
            raise ValueError("重复材料")
        if any(not item.title.lower().endswith((".pdf", ".xlsx")) for item in self.materials):
            raise ValueError("尽调材料须为 PDF 或 XLSX")
        return self


class DueDiligenceClarification(InternalModel):
    kind: Literal["clarify"] = "clarify"
    question: str


class DueDiligenceReport(InternalModel):
    kind: Literal["report"] = "report"
    markdown: NonblankOutput


type DueDiligenceOutcome = DueDiligenceClarification | DueDiligenceReport


class MaterialHeader(InternalModel):
    entity: str = ""
    identifier: str = ""
    available_on: date | None = None
    date_quote: str = ""
    period: str = ""
    role: MaterialRole = "other"
    replaces_on: date | None = None
    replacement_quote: str = ""
    date_origin: Literal["document", "user"] | None = None


class Segment(InternalModel):
    id: str
    material_id: str
    location: str
    text: str
    ocr: bool = False


class CandidateFact(InternalModel):
    metric: Metric
    segment_id: str
    locator: str
    period: str
    currency: Literal["CNY", "GBP", "USD", "EUR"]
    unit: Literal[1, 1000, 10000, 1000000]
    amount: Decimal = Field(allow_inf_nan=False, max_digits=24, decimal_places=8)
    quote: str = Field(min_length=1, max_length=1800)
    posted_on: date | None = None


class DisclosureCandidate(InternalModel):
    segment_id: str
    quote: str = Field(min_length=1, max_length=500)


class Findings(InternalModel):
    facts: list[CandidateFact] = Field(default_factory=list, max_length=50)
    disclosures: list[DisclosureCandidate] = Field(default_factory=list, max_length=20)


class Evidence(InternalModel):
    fact: CandidateFact
    material_id: str
    location: str

    @property
    def amount(self) -> Decimal:
        return self.fact.amount * self.fact.unit
