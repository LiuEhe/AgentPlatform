"""应用日志配置和请求 ID 中间件。"""

import logging
from asyncio import CancelledError
from time import gmtime, monotonic
from uuid import uuid4

from fastapi import FastAPI, Request

from app.core.config import Settings
from app.core.observability import NullObserver, bind_observation_attributes


def configure_logging(settings: Settings) -> None:
    """配置统一的应用日志格式。"""
    level = getattr(logging, settings.log_level)
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    formatter.converter = gmtime
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    logging.basicConfig(level=level, handlers=[handler], force=True)
    for logger_name in ("httpx", "httpcore", "httpx2", "httpcore2"):
        logging.getLogger(logger_name).setLevel(max(level, logging.WARNING))


def install_request_logging(app: FastAPI) -> None:
    """生成请求关联 ID，并在响应就绪时记录请求摘要。"""
    logger = logging.getLogger("app.request")

    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        request_id = str(uuid4())
        request.state.request_id = request_id
        observer = getattr(app.state, "observer", NullObserver())
        selected = request.method == "POST" and (
            request.url.path.startswith(f"{app.state.settings.api_prefix}/sessions")
            or request.url.path == f"{app.state.settings.api_prefix}/reviews"
        )
        active = observer if selected else NullObserver()
        started, status, trace_id = monotonic(), 500, None
        with bind_observation_attributes({"request_id": request_id}):
            try:
                with active.scope(
                    "http.request",
                    attributes={
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.scope.get("route", request.url.path).__str__(),
                    },
                ) as span:
                    trace_id = span.trace_id
                    response = await call_next(request)
                    status = response.status_code
                    span.update(attributes={"status_code": status})
                    response.headers["X-Request-ID"] = request_id
                    return response
            except CancelledError:
                status = None
                raise
            finally:
                if status is not None:
                    if status >= 500:
                        level, description = logging.ERROR, "服务端处理请求失败"
                    elif status >= 400:
                        level, description = logging.WARNING, "请求未成功"
                    else:
                        level = logging.DEBUG
                        description = "请求已受理" if status == 202 else "请求已响应"

                    route = getattr(request.scope.get("route"), "path_format", None) or "未进入路由"
                    details = f" | 请求 ID={request_id}"
                    if error_code := getattr(request.state, "error_code", None):
                        details += f" | 错误码={error_code}"
                    if trace_id:
                        details += f" | 追踪 ID={trace_id}"
                    logger.log(
                        level,
                        "%s | %s %s → HTTP %s，用时 %.1f ms%s",
                        description,
                        request.method,
                        route,
                        status,
                        (monotonic() - started) * 1000,
                        details,
                    )
