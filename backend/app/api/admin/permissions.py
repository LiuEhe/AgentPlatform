"""管理端 HTTP 路由的权限依赖。"""

from fastapi import Request

from app.api.identity.guard import actor
from app.schemas.admin_access import Permission


def require_permission(permission: Permission):
    async def authorize(request: Request):
        current = actor(request)
        await request.app.state.identity_store.require_permission(current, permission)
        return current

    return authorize
