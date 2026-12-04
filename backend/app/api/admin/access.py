"""管理端角色与审计查询。"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime

from app.api.admin.permissions import require_permission
from app.api.identity.guard import actor, payload
from app.core.errors import AppError
from app.schemas.admin_access import CreateRoleRequest, RoleId, UpdateRoleRequest

router = APIRouter(tags=["admin-access"])
manage_roles = Depends(require_permission("roles.manage"))


@router.get("/roles", dependencies=[Depends(require_permission("users.read"))])
async def list_roles(request: Request):
    roles = await request.app.state.admin_access_service.list_roles(actor(request))
    return {"items": roles}


@router.post("/roles", status_code=201, dependencies=[manage_roles])
async def create_role(request: Request):
    data = await payload(request, CreateRoleRequest)
    return await request.app.state.admin_access_service.create_role(actor(request), data)


@router.patch("/roles/{role_id}", dependencies=[manage_roles])
async def update_role(role_id: RoleId, request: Request):
    data = await payload(request, UpdateRoleRequest)
    return await request.app.state.admin_access_service.update_role(actor(request), role_id, data)


@router.get("/audit-events", dependencies=[Depends(require_permission("audit.read"))])
async def list_audit_events(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
    actor_user_id: UUID | None = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    target_type: Annotated[str | None, Query(max_length=64)] = None,
    target_id: Annotated[str | None, Query(max_length=256)] = None,
    start: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    end: Annotated[AwareDatetime | None, Query(alias="to")] = None,
):
    if start is not None and end is not None and start >= end:
        raise AppError("VALIDATION_ERROR", "审计查询起始时间必须早于结束时间", 422)
    return await request.app.state.admin_access_service.list_audit_events(
        actor(request), limit=limit, cursor=cursor, actor_user_id=actor_user_id, action=action,
        target_type=target_type, target_id=target_id, start=start, end=end,
    )
