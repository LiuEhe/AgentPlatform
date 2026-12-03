"""管理权限、角色与审计记录的共享契约。"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.identity import IdentityInput, validate_display_name

Permission = Literal[
    "monitoring.read", "agents.read", "agents.manage", "users.read", "users.manage",
    "sync.read", "sync.manage", "roles.manage", "audit.read",
]
RoleId = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_-]+$")]

IMPLIED_READ: dict[Permission, Permission] = {
    "agents.manage": "agents.read",
    "users.manage": "users.read",
    "sync.manage": "sync.read",
}


def effective_permissions(granted) -> tuple[Permission, ...]:
    permissions = set(granted)
    permissions.update(read for manage, read in IMPLIED_READ.items() if manage in permissions)
    return tuple(sorted(permissions))


class Role(BaseModel):
    role_id: str
    name: str
    protected: bool
    permissions: list[Permission]


def validate_role_permissions(value: list[Permission]) -> list[Permission]:
    if "roles.manage" in value:
        raise ValueError("角色管理权限只授予系统管理员角色")
    if len(value) != len(set(value)):
        raise ValueError("角色权限不能重复")
    return sorted(value)


class CreateRoleRequest(IdentityInput):
    name: str
    permissions: list[Permission] = Field(max_length=8)

    _name = field_validator("name", mode="before")(validate_display_name)
    _permissions = field_validator("permissions")(validate_role_permissions)


class UpdateRoleRequest(IdentityInput):
    name: str = Field(default=None, validate_default=False)
    permissions: list[Permission] = Field(default=None, max_length=8, validate_default=False)

    _name = field_validator("name", mode="before")(validate_display_name)
    _permissions = field_validator("permissions")(validate_role_permissions)


class AssignRolesRequest(IdentityInput):
    role_ids: list[RoleId] = Field(max_length=100)

    @field_validator("role_ids")
    @classmethod
    def unique_roles(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("用户角色不能重复")
        return sorted(value)


class AuditEvent(BaseModel):
    event_id: UUID
    occurred_at: datetime
    actor_user_id: UUID
    action: str
    target_type: str
    target_id: str
    request_id: str
    changes: dict[str, object]
