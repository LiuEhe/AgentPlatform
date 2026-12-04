"""管理端账号列表与操作。"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from app.api.admin.permissions import require_permission
from app.api.identity.guard import actor, payload
from app.schemas.admin_access import AssignRolesRequest
from app.schemas.identity import CreateUserRequest, ResetPasswordRequest, StatusRequest

router = APIRouter(prefix="/users", tags=["admin-users"])
read_users = Depends(require_permission("users.read"))
manage_users = Depends(require_permission("users.manage"))
manage_roles = Depends(require_permission("roles.manage"))


@router.get("", dependencies=[read_users])
async def list_users(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
    query: Annotated[str | None, Query(max_length=128)] = None,
    status: Literal["active", "disabled"] | None = None,
    source_key: Annotated[str | None, Query(max_length=64)] = None,
):
    page = await request.app.state.admin_user_service.list_users(
        actor(request), limit=limit, cursor=cursor, query=query.strip() if query else None,
        status=status, source_key=source_key,
    )
    return {"items": page.items, "next_cursor": page.next_cursor}


@router.post("", status_code=201, dependencies=[manage_users])
async def create_user(request: Request):
    data = await payload(request, CreateUserRequest)
    return await request.app.state.admin_user_service.create_user(
        actor(request), data.username, data.display_name, data.temporary_password,
    )


@router.get("/{user_id}", dependencies=[read_users])
async def read_profile(user_id: UUID, request: Request):
    return await request.app.state.admin_user_service.read_profile(actor(request), user_id)


@router.get("/{user_id}/avatar", dependencies=[read_users])
async def read_avatar(user_id: UUID, request: Request):
    content = await request.app.state.avatar_service.read_avatar(
        actor(request), target_user_id=user_id,
    )
    return Response(content, media_type="image/png", headers={"X-Content-Type-Options": "nosniff"})


@router.patch("/{user_id}", dependencies=[manage_users])
async def status(user_id: UUID, request: Request):
    data = await payload(request, StatusRequest)
    service = request.app.state.admin_user_service
    return await service.set_status(actor(request), user_id, data.status)


@router.post("/{user_id}/password-reset", status_code=204, dependencies=[manage_users])
async def reset_password(user_id: UUID, request: Request):
    data = await payload(request, ResetPasswordRequest)
    await request.app.state.admin_user_service.reset_password(
        actor(request), user_id, data.temporary_password,
    )
    return Response(status_code=204)


@router.put("/{user_id}/roles", dependencies=[manage_roles])
async def assign_roles(user_id: UUID, request: Request):
    data = await payload(request, AssignRolesRequest)
    return await request.app.state.admin_access_service.assign_user_roles(
        actor(request), user_id, data.role_ids,
    )
