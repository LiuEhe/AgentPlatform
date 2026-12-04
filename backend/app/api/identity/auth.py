"""账号身份相关的 HTTP 入口。"""

from fastapi import APIRouter, Request
from fastapi.responses import Response

from app.api.identity.guard import actor, cookie_name, payload
from app.schemas.identity import LoginRequest, PasswordRequest, RegisterRequest

router = APIRouter(prefix="/auth", tags=["auth"])


def auth_view(context):
    return {"user": context.user, "auth_session_id": str(context.auth_session_id),
            "csrf_token": context.csrf_token, "expires_at": context.expires_at,
            "permissions": context.permissions}


def source_ip(request):
    return request.client.host if request.client else "unknown"


@router.post("/register", status_code=201)
async def register(request: Request):
    data = await payload(request, RegisterRequest)
    return await request.app.state.auth_service.register(
        data.username, data.display_name, data.password, source_ip=source_ip(request),
    )


@router.post("/login")
async def login(request: Request, response: Response):
    data = await payload(request, LoginRequest)
    settings = request.app.state.settings
    grant = await request.app.state.auth_service.login(
        data.username, data.password, source_ip=source_ip(request),
        old_token=request.cookies.get(cookie_name(settings)),
    )
    response.set_cookie(cookie_name(settings), grant.cookie_token, httponly=True,
                        secure=settings.app_env != "development", samesite="lax", path="/")
    return auth_view(grant.context)


@router.get("/me")
async def me(request: Request):
    return auth_view(actor(request))


@router.post("/logout", status_code=204)
async def logout(request: Request):
    current = getattr(request.state, "actor", None)
    if current is not None:
        await request.app.state.auth_service.logout(current)
    return Response(status_code=204)


@router.post("/password", status_code=204)
async def change_password(request: Request):
    data = await payload(request, PasswordRequest)
    await request.app.state.auth_service.change_password(
        actor(request), data.current_password, data.new_password,
    )
    return Response(status_code=204)
