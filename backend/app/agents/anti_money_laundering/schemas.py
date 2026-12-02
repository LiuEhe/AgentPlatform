"""反洗钱助手的私有输入、流水与研判契约。"""

from datetime import date, time
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.conversation_turn import TurnMaterial


class AmlModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AmlScope(AmlModel):
    account: str = Field(min_length=1, max_length=64, pattern=r"^[0-9]+$")
    start: date
    end: date
    timezone: str
    customer_name: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def check_scope(self):
        if self.start > self.end:
            raise ValueError("调查起始日晚于截止日")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("调查时区无效") from exc
        return self


class EvidenceRef(AmlModel):
    id: str
    source_id: str
    kind: Literal["xlsx", "pdf", "docx", "user_message"]
    location: str
    title: str
    quote: str = ""
    row: int | None = None
    ocr: bool = False


class LedgerIssue(AmlModel):
    message: str
    source: EvidenceRef


class Transaction(AmlModel):
    source: EvidenceRef
    day: date
    time: time
    direction: Literal["incoming", "outgoing"]
    currency: str
    original: str
    cents: int
    balance_cents: int
    serial: str = ""
    counterparty: str = ""
    counterparty_name: str = ""
    account_name: str = ""
    summary: str = ""
    reference: str = ""
    payroll: bool = False
    cross_border: bool = False
    proxy_cash_deposit: bool = False
    payment_wallet: bool = False
    kind: Literal["ordinary", "refund", "reversal"] = "ordinary"
    matched_row: int | None = None


class Finding(AmlModel):
    id: str
    text: str
    evidence_ids: tuple[str, ...]
    signal: str = ""


class FundTotal(AmlModel):
    label: str
    cents: int
    count: int
    evidence_ids: tuple[str, ...]


class LedgerReview(AmlModel):
    rows: tuple[Transaction, ...] = ()
    issues: tuple[LedgerIssue, ...] = ()
    findings: tuple[Finding, ...] = ()
    opening_cents: int | None = None
    closing_cents: int | None = None
    received_cents: int = 0
    paid_cents: int = 0
    reversal_net_cents: int = 0
    fund_sources: tuple[FundTotal, ...] = ()
    fund_destinations: tuple[FundTotal, ...] = ()


Verdict = Literal["suspected", "no_clear_suspicion", "insufficient_evidence"]


class AmlAssessmentInput(AmlModel):
    scope: AmlScope
    ledger: TurnMaterial
    diligence: TurnMaterial
    supporting: tuple[TurnMaterial, ...] = ()


class ExtractedFact(AmlModel):
    category: Literal["account", "identity", "explanation", "audit_opinion", "concern", "gap"]
    evidence_id: str
    quote: str = Field(min_length=1, max_length=500)
    value: str = Field(min_length=1, max_length=300)


class Extraction(AmlModel):
    facts: list[ExtractedFact] = Field(max_length=40)


class FindingReview(AmlModel):
    finding_id: str
    disposition: Literal["explained", "unexplained", "not_assessable"]
    reason: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(max_length=8)


class SuspicionReview(AmlModel):
    verdict: Verdict
    items: list[FindingReview] = Field(max_length=500)
    next_steps: list[str] = Field(default_factory=list, max_length=12)


class AmlOutcome(AmlModel):
    verdict: Verdict
    markdown: str
