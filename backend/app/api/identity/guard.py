"""共享请求身份、浏览器来源与会话上下文保护。"""

import hmac
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from pydantic import ValidationError

from app.core.errors import AppError, app_error_response
from app.schemas.identity import AuthContext


def cookie_name(settings):
    return "agent-platform-session-dev" if settings.app_env == "development" else (
        "__Host-agent-platform-session"
    )


def check_origin(request):
    origin = request.headers.get("origin")
    if origin is None:
        parsed = urlsplit(request.headers.get("referer", ""))
        origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
    if origin not in request.app.state.settings.auth_trusted_origins:
        raise AppError("CSRF_REJECTED", "请求来源无效，请从平台页面重试", 403)


def check_context(request, actor, *, stream=False):
    expected = request.query_params.get("auth_session_id") if stream else (
        request.headers.get("x-auth-session-id")
    )
    if expected != str(actor.auth_session_id):
        raise AppError("AUTH_CONTEXT_CHANGED", "登录状态已改变，请重新确认登录", 409)


def check_csrf(request, actor):
    supplied = request.headers.get("x-csrf-token", "")
    if not hmac.compare_digest(supplied.encode(), actor.csrf_token.encode()):
        raise AppError("CSRF_REJECTED", "请求校验失败，请重新打开页面", 403)


def actor(request):
    return request.state.actor


async def payload(request, model):
    if request.headers.get("content-type", "").split(";", 1)[0].strip() != "application/json":
        raise AppError("VALIDATION_ERROR", "请提交JSON数据", 422)
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > 16384:
            raise AppError("AUTH_REQUEST_TOO_LARGE", "账号请求超过大小限制", 413)
        body.extend(part)
    try:
        return model.model_validate_json(body)
    except ValidationError:
        raise AppError("VALIDATION_ERROR", "账号信息格式无效，请检查填写内容", 422) from None


def install_auth_guard(
    app: FastAPI, *, authorize_request: Callable[[Request, AuthContext], Awaitable[None]],
) -> None:
    @app.middleware("http")
    async def protect(request, call_next):
        prefix = request.app.state.settings.api_prefix
        path = request.url.path.rstrip("/")
        if not path.startswith(prefix + "/") or request.method == "OPTIONS":
            return await call_next(request)
        try:
            write = request.method not in {"GET", "HEAD", "OPTIONS"}
            if write:
                check_origin(request)
            public = {prefix + "/agents", prefix + "/auth/register", prefix + "/auth/login"}
            if path not in public:
                service = request.app.state.auth_service
                try:
                    current = await service.authenticate(request.cookies.get(
                        cookie_name(request.app.state.settings),
                    ))
                except AppError as exc:
                    if path != prefix + "/auth/logout" or exc.code != "AUTH_REQUIRED":
                        raise
                    current = None
                request.state.actor = current
                if current is not None:
                    if path != prefix + "/auth/me":
                        check_context(request, current, stream=path.endswith("/events"))
                        if write:
                            check_csrf(request, current)
                    if current.user.must_change_password and path not in {
                        prefix + "/auth/me", prefix + "/auth/password", prefix + "/auth/logout",
                    }:
                        raise AppError("PASSWORD_CHANGE_REQUIRED", "请先修改临时密码", 403)
                    await authorize_request(request, current)
            response = await call_next(request)
        except AppError as exc:
            response = app_error_response(request, exc)
        response.headers["Cache-Control"] = "no-store"
        vary = response.headers.get("Vary", "")
        response.headers["Vary"] = vary + ", Cookie" if vary else "Cookie"
        return response
