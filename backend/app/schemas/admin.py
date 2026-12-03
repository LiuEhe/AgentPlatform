"""目录同步的来源契约、确认输入与批次输出。"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.identity import normalize_username, validate_display_name

DirectoryAction = Literal["create", "update", "disable", "conflict", "missing"]


class DirectoryPerson(BaseModel):
    external_id: str = Field(min_length=1, max_length=256)
    username: str
    display_name: str
    email: EmailStr | None = None
    status: Literal["active", "departed"]

    _username = field_validator("username")(normalize_username)
    _display_name = field_validator("display_name")(validate_display_name)


class DirectorySnapshot(BaseModel):
    people: list[DirectoryPerson]
    complete: bool


class DirectoryBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: UUID
    user_id: UUID


class DirectoryApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed_disable_item_ids: list[UUID]
    bindings: list[DirectoryBinding]


class DirectoryBatchView(BaseModel):
    batch_id: UUID
    source_key: str
    status: Literal["preview", "failed", "applied"]
    counts: dict[DirectoryAction, int]
    created_at: datetime
    applied_at: datetime | None
    error_code: str | None


class DirectoryCandidateView(BaseModel):
    user_id: UUID
    username: str
    display_name: str


class DirectoryItemView(BaseModel):
    item_id: UUID
    external_id: str
    action: DirectoryAction
    username: str | None
    display_name: str | None
    email: str | None
    user_id: UUID | None
    candidates: list[DirectoryCandidateView]
    applied: bool
