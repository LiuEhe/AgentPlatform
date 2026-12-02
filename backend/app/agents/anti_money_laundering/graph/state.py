"""反洗钱研判图使用的运行上下文与私有状态。"""

from dataclasses import dataclass
from typing import TypedDict

from langchain_core.language_models.chat_models import BaseChatModel

from app.agents.anti_money_laundering.schemas import (
    AmlAssessmentInput,
    AmlOutcome,
    EvidenceRef,
    ExtractedFact,
    Finding,
    LedgerReview,
    SuspicionReview,
)


@dataclass(frozen=True)
class AmlAssessmentContext:
    model: BaseChatModel


class AmlAssessmentState(TypedDict, total=False):
    request: AmlAssessmentInput
    ledger: LedgerReview
    evidence: dict[str, EvidenceRef]
    facts: tuple[ExtractedFact, ...]
    gaps: tuple[str, ...]
    findings: tuple[Finding, ...]
    review: SuspicionReview
    outcome: AmlOutcome
