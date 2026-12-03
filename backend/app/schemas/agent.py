"""智能体目录、启停状态及调用元数据。"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, model_validator


class AgentMetadata(BaseModel):
    agent_id: str
    name: str
    description: str
    enabled: bool


class AgentAdminView(AgentMetadata):
    updated_at: datetime
    registered: bool | None


class AgentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool


InvocationEntry = Literal["conversation", "review", "child"]
InvocationStatus = Literal["running", "succeeded", "failed", "cancelled", "interrupted"]


@dataclass(frozen=True)
class AgentInvocation:
    invocation_id: UUID
    parent_invocation_id: UUID | None
    session_id: UUID | None
    run_id: UUID | None
    request_id: str | None
    trace_id: str | None
    agent_id: str
    model_id: str | None
    entry: InvocationEntry


class AgentInvocationView(BaseModel):
    invocation_id: UUID
    parent_invocation_id: UUID | None
    session_id: UUID | None
    run_id: UUID | None
    request_id: str | None
    trace_id: str | None
    agent_id: str
    model_id: str | None
    entry: InvocationEntry
    status: InvocationStatus
    error_code: str | None
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None


class AgentInvocationPage(BaseModel):
    items: list[AgentInvocationView]
    next_cursor: str | None


class InvocationFilters(BaseModel):
    started_from: AwareDatetime | None = Field(default=None, alias="from")
    started_to: AwareDatetime | None = Field(default=None, alias="to")
    agent_id: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,63}$")
    model_id: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[^\x00]+$")
    status: InvocationStatus | None = None
    entry: InvocationEntry | None = None
    invocation_id: UUID | None = None
    request_id: str | None = Field(default=None, max_length=128, pattern=r"^[^\x00]+$")
    trace_id: str | None = Field(default=None, max_length=128, pattern=r"^[^\x00]+$")
    session_id: UUID | None = None
    run_id: UUID | None = None
    parent_invocation_id: UUID | None = None
    error_code: str | None = Field(default=None, max_length=128, pattern=r"^[^\x00]+$")

    @model_validator(mode="after")
    def validate_range(self):
        if self.started_from and self.started_to and self.started_from >= self.started_to:
            raise ValueError("调用开始时间范围无效")
        return self


class InvocationErrorCount(BaseModel):
    error_code: str
    count: int


class InvocationBucket(BaseModel):
    started_at: datetime
    succeeded: int
    failed: int
    cancelled: int
    interrupted: int


class MonitoringOverview(BaseModel):
    observer_configured: bool
    total: int
    running: int
    succeeded: int
    failed: int
    cancelled: int
    interrupted: int
    root_count: int
    child_count: int
    success_rate: float | None
    p95_duration_ms: int | None
    errors: list[InvocationErrorCount]
    timeline: list[InvocationBucket]
