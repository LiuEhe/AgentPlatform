"""应用异常及统一错误响应。"""

import logging
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class AppError(Exception):
    """可安全返回给 API 调用方的应用异常。"""

    def __init__(self, code: str, message: str, status_code: int, *,
                 retry_after_seconds: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


def request_id_for(request: Request) -> str:
    """读取中间件设置的请求 ID，未设置时创建一个。"""
    return getattr(request.state, "request_id", str(uuid4()))


def app_error_response(request: Request, exc: AppError) -> JSONResponse:
    request.state.error_code = exc.code
    return JSONResponse(
        status_code=exc.status_code,
        headers={"Retry-After": str(exc.retry_after_seconds)}
        if exc.retry_after_seconds is not None else None,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "request_id": request_id_for(request),
            }
        },
    )


def install_error_handlers(app: FastAPI) -> None:
    """注册统一异常响应，不把内部异常细节返回给客户端。"""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return app_error_response(request, exc)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request.state.error_code = "VALIDATION_ERROR"
        details: list[dict[str, Any]] = [
            {"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
            for item in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "请求参数无效",
                    "request_id": request_id_for(request),
                    "details": details,
                }
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "服务端发生未处理的异常 | 异常类型=%s | 请求 ID=%s",
            type(exc).__name__,
            request_id_for(request),
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "服务内部错误",
                    "request_id": request_id_for(request),
                }
            },
        )
