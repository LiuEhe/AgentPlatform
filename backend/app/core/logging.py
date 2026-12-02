"""应用日志配置和请求 ID 中间件。"""

import asyncio
import logging
from asyncio import CancelledError
from copy import copy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, Request

from app.core.config import Settings
from app.core.observability import NullObserver, bind_observation_attributes

_LOG_DIR = Path(__file__).resolve().parents[2] / "logs"
_LOG_RETENTION_DAYS = 3
_LOG_TIMEZONE = timezone(timedelta(hours=8))


class _SafeLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        if record.exc_info or record.exc_text or record.stack_info:
            record = copy(record)
            exception_type = record.exc_info[0] if record.exc_info else None
            record.exc_info = record.stack_info = None
            record.exc_text = f"异常类型={exception_type.__name__}" if exception_type else None
        return super().format(record)


class _DailyLogHandler(logging.FileHandler):
    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._day = datetime.now(_LOG_TIMEZONE).date()
        super().__init__(
            directory / f"{self._day}.log",
            encoding="utf-8", errors="backslashreplace", delay=True,
        )

    def _remove_expired(self) -> None:
        """只清理超过保留日期的每日日志文件。"""
        cutoff = self._day - timedelta(days=_LOG_RETENTION_DAYS - 1)
        for logfile in self._directory.glob("????-??-??.log"):
            if logfile.is_symlink() or not logfile.is_file():
                continue
            try:
                log_day = date.fromisoformat(logfile.stem)
            except ValueError:
                continue
            if log_day < cutoff:
                logfile.unlink(missing_ok=True)

    def maintain(self) -> None:
        self.acquire()
        try:
            today = datetime.now(_LOG_TIMEZONE).date()
            if today != self._day:
                stream, self.stream = self.stream, None
                if stream is not None:
                    stream.close()
                self.baseFilename = str(self._directory / f"{today}.log")
                self._day = today
            self._remove_expired()
        finally:
            self.release()

    def emit(self, record: logging.LogRecord) -> None:
        if datetime.now(_LOG_TIMEZONE).date() != self._day:
            try:
                self.maintain()
            except OSError:
                self.handleError(record)
        try:
            super().emit(record)
        except OSError:
            self.handleError(record)


async def maintain_log_files(handler: _DailyLogHandler) -> None:
    """空闲时也检查保留期，遇到暂时占用则下一轮重试。"""
    logger = logging.getLogger(__name__)
    while True:
        await asyncio.sleep(60)
        try:
            await asyncio.to_thread(handler.maintain)
        except OSError as exc:
            logger.warning("过期日志清理失败 | 异常类型=%s", type(exc).__name__)


def configure_logging(settings: Settings) -> _DailyLogHandler:
    """同时向终端和按日轮转的 UTF-8 文件写入服务日志。"""
    level = getattr(logging, settings.log_level)
    formatter = _SafeLogFormatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    formatter.converter = (
        lambda timestamp: datetime.fromtimestamp(timestamp, _LOG_TIMEZONE).timetuple()
    )
    _LOG_DIR.mkdir(parents=True, exist_ok=True)
    console_handler = logging.StreamHandler()
    file_handler = _DailyLogHandler(_LOG_DIR)
    for handler in (console_handler, file_handler):
        handler.setFormatter(formatter)
    logging.basicConfig(level=level, handlers=[console_handler, file_handler], force=True)
    file_handler.maintain()

    server = logging.getLogger("uvicorn")
    for handler in server.handlers[:]:
        server.removeHandler(handler)
    server.propagate = True
    for logger_name in ("httpx", "httpcore", "httpx2", "httpcore2"):
        logging.getLogger(logger_name).setLevel(max(level, logging.WARNING))
    return file_handler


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
