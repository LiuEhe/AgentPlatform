"""尽调会话续办状态与单轮取证状态。"""

from dataclasses import dataclass
from typing import Annotated, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.channels import UntrackedValue

from app.agents.due_diligence.schemas import (
    CandidateFact,
    DisclosureCandidate,
    DueDiligenceAction,
    DueDiligenceInput,
    DueDiligenceOutcome,
    Evidence,
    MaterialHeader,
    Segment,
)
from app.schemas.conversation_turn import ConversationTurnInput, MaterialReader


@dataclass(frozen=True)
class DueDiligenceContext:
    model: BaseChatModel


@dataclass(frozen=True)
class DueDiligenceConversationContext:
    turn: ConversationTurnInput
    read_materials: MaterialReader
    model: BaseChatModel


class DueDiligenceConversationState(TypedDict, total=False):
    pending_scope: dict[str, object] | None
    last_completed_run_id: str | None
    action: Annotated[DueDiligenceAction, UntrackedValue(DueDiligenceAction)]
    outcome: Annotated[DueDiligenceOutcome, UntrackedValue(DueDiligenceOutcome)]
    reply: Annotated[str, UntrackedValue(str)]


class DueDiligenceState(TypedDict, total=False):
    request: DueDiligenceInput
    headers: dict[str, MaterialHeader]
    admitted: tuple[str, ...]
    superseded: dict[str, str]
    exclusions: dict[str, str]
    segments: tuple[Segment, ...]
    candidates: tuple[CandidateFact, ...]
    disclosure_candidates: tuple[DisclosureCandidate, ...]
    disclosures: tuple[DisclosureCandidate, ...]
    verified: tuple[Evidence, ...]
    omitted: tuple[str, ...]
    calls: int
    outcome: DueDiligenceOutcome
