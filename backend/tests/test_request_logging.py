import logging
from types import SimpleNamespace

import pytest
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.testclient import TestClient
from test_observability_runtime import RecordingObserver

from app.api.client.conversation_access import authorize_client_request
from app.api.identity.guard import install_auth_guard
from app.core.config import Settings
from app.core.errors import AppError, install_error_handlers
from app.core.logging import install_request_logging


@pytest.mark.parametrize(
    ("method", "path", "status", "level", "route"),
    [
        ("GET", "/runs/sample-run", 200, logging.DEBUG, "/sessions/runs/{run_id}"),
        ("POST", "/runs/sample-run", 202, logging.DEBUG, "/sessions/runs/{run_id}"),
        ("GET", "/runs/missing", 404, logging.WARNING, "/sessions/runs/{run_id}"),
        ("GET", "/runs/unavailable", 503, logging.ERROR, "/sessions/runs/{run_id}"),
        ("GET", "/unknown/sample-run", 404, logging.WARNING, "未进入路由"),
    ],
)
def test_request_summary(method, path, status, level, route, caplog):
    app = FastAPI()
    app.state.settings = Settings(_env_file=None, api_prefix="/api")
    app.state.observer = RecordingObserver()
    install_request_logging(app)
    install_error_handlers(app)
    router = APIRouter(prefix="/sessions")

    @router.api_route("/runs/{run_id}", methods=["GET", "POST"])
    async def read_run(run_id: str, request: Request) -> Response:
        if request.method == "POST":
            return Response(status_code=202)
        if run_id == "missing":
            raise AppError("CONVERSATION_NOT_FOUND", "private-error-content", 404)
        if run_id == "unavailable":
            raise AppError("SERVICE_NOT_READY", "private-error-content", 503)
        return Response()

    app.include_router(router, prefix="/api")
    with TestClient(app) as client, caplog.at_level(logging.DEBUG, logger="app.request"):
        response = client.request(method, f"/api/sessions{path}", params={"query": "private-value"})

    assert response.status_code == status
    [record] = [record for record in caplog.records if record.name == "app.request"]
    assert record.levelno == level
    message = record.getMessage()
    description = {
        202: "请求已受理",
        404: "请求未成功",
        503: "服务端处理请求失败",
    }.get(status, "请求已响应")
    assert message.startswith(f"{description} | {method} {route} → HTTP {status}，用时 ")
    assert f"请求 ID={response.headers['X-Request-ID']}" in message
    if method == "POST":
        assert "追踪 ID=trace" in message
    else:
        assert "追踪 ID" not in message
    error = response.json().get("error") if response.content else None
    if error:
        assert f"错误码={error['code']}" in message
    assert "sample-run" not in message
    assert "private-value" not in message
    assert "private-error-content" not in message


def test_request_rejected_before_routing_logs_error_code(caplog):
    app = FastAPI()
    app.state.settings = Settings(_env_file=None, api_prefix="/api")

    async def authenticate(_cookie):
        raise AppError("AUTH_REQUIRED", "请先登录", 401)

    app.state.auth_service = SimpleNamespace(authenticate=authenticate)
    install_auth_guard(app, authorize_request=authorize_client_request)
    install_request_logging(app)

    with TestClient(app) as client:
        response = client.get("/api/sessions/private-session-id")

    assert response.status_code == 401
    request_id = response.headers["X-Request-ID"]
    assert response.json()["error"]["request_id"] == request_id
    [record] = [record for record in caplog.records if record.name == "app.request"]
    assert record.levelno == logging.WARNING
    assert f"请求 ID={request_id} | 错误码=AUTH_REQUIRED" in record.getMessage()
    assert "private-session-id" not in record.getMessage()
