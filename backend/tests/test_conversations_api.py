import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app
from app.schemas.conversation import MessageCreate, RunEvent, RunView


def test_delete_contract_errors_and_no_model(monkeypatch):
    from app.core.errors import AppError

    with TestClient(create_app(Settings(_env_file=None))) as client:
        sid = client.post("/api/v1/sessions").json()["session_id"]
        assert client.delete("/api/v1/sessions/invalid").status_code == 404
        for code, status in (("CONVERSATION_BUSY", 409),
                             ("CONVERSATION_DELETE_INCOMPLETE", 503),
                             ("STORAGE_UNAVAILABLE", 503)):
            async def fail(_actor, _sid, *, agent_id=None, code=code, status=status):
                assert agent_id is None
                raise AppError(code, "safe error", status)
            with monkeypatch.context() as patch:
                patch.setattr(client.app.state.conversation_service, "delete", fail)
                response = client.delete(f"/api/v1/sessions/{sid}")
                assert response.status_code == status
                assert response.json()["error"]["code"] == code
                assert response.json()["error"]["request_id"]
        response = client.delete(f"/api/v1/sessions/{sid}")
        assert response.status_code == 204
        assert response.content == b""
        assert client.get(f"/api/v1/sessions/{sid}").status_code == 404
        assert client.delete(f"/api/v1/sessions/{sid}").status_code == 204


def test_delete_cors_preflight_keeps_origin_policy():
    with TestClient(create_app(Settings(_env_file=None))) as client:
        origin = client.app.state.settings.cors_origins[0]
        response = client.options("/api/v1/sessions/example", headers={
            "Origin": origin, "Access-Control-Request-Method": "DELETE",
        })
        assert response.status_code == 200
        assert "DELETE" in response.headers["access-control-allow-methods"]
        assert client.options("/api/v1/sessions/example", headers={
            "Origin": "https://untrusted.invalid", "Access-Control-Request-Method": "DELETE",
        }).status_code == 400


def settings(**updates):
    return Settings(_env_file=None, llm_model="test", llm_api_key="test", **updates)


def test_selected_models_and_authenticated_attachment_preview(
    monkeypatch, fake_model_factory, docx_bytes_factory,
):
    review_calls = []

    def build_model(config):
        async def reply(schema, _messages):
            await asyncio.sleep(0.01)
            if schema and schema.__name__ == "IntentDecision":
                return {"intent": "general_chat", "action": "answer"}
            if schema:
                review_calls.append((config.llm_model, schema.__name__))
                return schema()
            return "使用 " + config.llm_model

        return fake_model_factory(reply)

    monkeypatch.setattr("app.main.create_llm_service", build_model)
    with TestClient(create_app(settings(llm_models=[
        {"id": "alt", "model": "second", "label": "第二模型"},
    ]))) as client:
        directory = client.get("/api/v1/models").json()
        assert directory == {"default_model_id": "default", "models": [
            {"id": "default", "label": "test", "review": True},
            {"id": "alt", "label": "第二模型", "review": True},
        ]}
        first = client.post("/api/v1/sessions").json()["session_id"]
        second = client.post("/api/v1/sessions").json()["session_id"]
        uploaded = client.post(f"/api/v1/sessions/{first}/files", files={
            "file": ("材料.docx", docx_bytes_factory(body="第一条 核查原文")),
        })
        assert uploaded.status_code == 201
        attachment = uploaded.json()["file_id"]
        preview = client.get(f"/api/v1/sessions/{first}/files/{attachment}/preview")
        assert preview.status_code == 200 and "核查原文" in preview.text
        assert preview.headers["cache-control"] == "no-store"
        other_preview = f"/api/v1/sessions/{second}/files/{attachment}/preview"
        assert client.get(other_preview).status_code == 404
        first_url = f"/api/v1/sessions/{first}/messages"
        payload = {"client_message_id": "m1", "content": "你好", "model_id": "alt"}
        assert client.post(first_url, json={**payload, "model_id": "unknown"}).status_code == 422
        one = client.post(first_url, json=payload).json()
        two = client.post(
            f"/api/v1/sessions/{second}/messages",
            json={"client_message_id": "m2", "content": "你好"},
        ).json()
        assert client.post(first_url, json=payload).json()["run_id"] == one["run_id"]
        assert client.post(first_url, json={**payload, "model_id": "default"}).status_code == 409
        for session, started, model_id, answer in (
            (first, one, "alt", "使用 second"), (second, two, "default", "使用 test"),
        ):
            for _ in range(150):
                run = client.get(f"/api/v1/sessions/{session}/runs/{started['run_id']}").json()
                if run["status"] in {"succeeded", "failed"}:
                    break
            assert run["status"] == "succeeded", run
            assert run["model_id"] == model_id
            assert run["message"]["content"] == answer
            assert run["message"]["model_id"] == model_id
        review = client.post("/api/v1/reviews", data={
            "review_mode": "standard_document", "model_id": "alt",
        }, files={
            "file": ("草稿.docx", docx_bytes_factory()),
            "standard_file": ("标准.docx", docx_bytes_factory(title="标准")),
        })
        assert review.status_code == 200
        assert ("second", "StandardReviewOutput") in review_calls
        assert {name for name, _ in review_calls} == {"second"}
        review_calls.clear()
        default_review = client.post("/api/v1/reviews", data={
            "review_mode": "standard_document",
        }, files={
            "file": ("草稿.docx", docx_bytes_factory()),
            "standard_file": ("标准.docx", docx_bytes_factory(title="标准")),
        })
        assert default_review.status_code == 200
        assert ("test", "StandardReviewOutput") in review_calls
        assert {name for name, _ in review_calls} == {"test"}


def test_create_and_chat_without_multipart(monkeypatch, fake_model_factory):
    async def handler(schema, messages):
        return {"intent": "general_chat", "action": "answer"} if schema else "你好，随时可以聊。"

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(handler))
    with TestClient(create_app(settings())) as client:
        created = client.post("/api/v1/sessions")
        assert created.status_code == 201
        id = created.json()["session_id"]
        sent = client.post(
            f"/api/v1/sessions/{id}/messages",
            json={"client_message_id": "m1", "content": "你好"},
        )
        assert sent.status_code == 202
        run_id = sent.json()["run_id"]
        for _ in range(100):
            run = client.get(f"/api/v1/sessions/{id}/runs/{run_id}").json()
            if run["status"] in {"succeeded", "failed"}:
                break
        assert run["status"] == "succeeded"
        assert run["message"]["agent_call"] is None
        assert run["message"]["content"] == "你好，随时可以聊。"


def test_no_model_allows_session_but_not_execution():
    with TestClient(
        create_app(Settings(_env_file=None, llm_model=None, llm_api_key=None))
    ) as client:
        id = client.post("/api/v1/sessions").json()["session_id"]
        response = client.post(
            f"/api/v1/sessions/{id}/messages",
            json={"client_message_id": "m1", "content": "你好"},
        )
        assert response.status_code == 503
        assert client.get("/api/v1/sessions/missing").status_code == 404


def test_sse_uses_standard_events_and_prevalidates_unknown_runs(monkeypatch, fake_model_factory):
    import json

    async def handler(schema, messages):
        return {"intent": "general_chat", "action": "answer"} if schema else "你好\n第二行"

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(handler))
    with TestClient(create_app(settings())) as client:
        params = {'auth_session_id': client.headers['X-Auth-Session-ID']}
        assert (
            client.get("/api/v1/sessions/missing/runs/missing/events", params=params).status_code
            == 404
        )
        id = client.post("/api/v1/sessions").json()["session_id"]
        assert (
            client.get(f"/api/v1/sessions/{id}/runs/missing/events", params=params).status_code
            == 404
        )
        run = client.post(
            f"/api/v1/sessions/{id}/messages",
            json={"client_message_id": "sse", "content": "你好"},
        ).json()
        with client.stream(
            "GET", f"/api/v1/sessions/{id}/runs/{run['run_id']}/events", params=params
        ) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            assert response.headers["x-accel-buffering"] == "no"
            assert response.headers["cache-control"] == "no-store"
            lines = list(response.iter_lines())
        assert "retry: 3000" in lines
        assert "event: snapshot" in lines and "event: done" in lines
        payloads = [json.loads(line[6:]) for line in lines if line.startswith("data: ")]
        assert payloads[-1]["run"]["message"]["content"] == "你好\n第二行"


@pytest.mark.parametrize("ending", ["done", "disconnect"])
def test_sse_idle_ping_keeps_iterator_alive_and_closes_on_end_or_disconnect(
    actor, monkeypatch, ending
):
    # 缩短框架的测试时钟；业务流等待实际收到 ping 后才结束，不靠固定 sleep。
    monkeypatch.setattr("fastapi.routing._PING_INTERVAL", 0.01)

    async def scenario():
        ping_received = asyncio.Event()
        disconnected = asyncio.Event()
        closed = False
        run = RunView(run_id="run", client_message_id="m1", status="running", stage="正在回答")

        async def events():
            nonlocal closed
            try:
                yield RunEvent(event="snapshot", run=run)
                await ping_received.wait()
                if ending == "disconnect":
                    await asyncio.Event().wait()
                yield RunEvent(event="done", run=run.model_copy(update={"status": "succeeded"}))
            finally:
                closed = True

        # This checks official response framing/heartbeat separately from authentication tests.
        from fastapi import FastAPI

        from app.api.client.conversations import router
        app = FastAPI()
        app.include_router(router, prefix='/api/v1')
        @app.middleware('http')
        async def fixed_identity(request, call_next):
            request.state.actor = actor
            return await call_next(request)
        async def live(context):
            return context
        app.state.auth_service = SimpleNamespace(assert_live=live)
        async def prepare_events(*args):
            return events()
        app.state.conversation_service = SimpleNamespace(stream_run=prepare_events)
        bodies = []

        async def send(message):
            if message["type"] == "http.response.body":
                body = message.get("body", b"")
                bodies.append(body)
                if b": ping\n\n" in body:
                    ping_received.set()
                    if ending == "disconnect":
                        disconnected.set()

        async def receive():
            await disconnected.wait()
            return {"type": "http.disconnect"}

        await asyncio.wait_for(
            app(
                {
                    "type": "http",
                    "asgi": {"version": "3.0", "spec_version": "2.0"},
                    "http_version": "1.1",
                    "method": "GET",
                    "scheme": "http",
                    "path": "/api/v1/sessions/session/runs/run/events",
                    "query_string": b"",
                    "headers": [],
                    "server": ("test", 80),
                    "client": ("test", 1234),
                },
                receive,
                send,
            ),
            timeout=1,
        )
        assert ping_received.is_set() and closed
        if ending == "done":
            assert b"event: done\n" in b"".join(bodies)

    asyncio.run(scenario())


def test_upload_and_input_boundaries(docx_bytes_factory):
    with TestClient(
        create_app(Settings(_env_file=None, llm_model=None, llm_api_key=None))
    ) as client:
        id = client.post("/api/v1/sessions").json()["session_id"]
        response = client.post(
            f"/api/v1/sessions/{id}/files",
            files={"file": ("草稿.docx", docx_bytes_factory())},
        )
        assert response.status_code == 201
        assert (
            response.json()["original_name"] == "草稿.docx" and response.json()["content_chars"] > 0
        )
        assert client.get(f"/api/v1/sessions/{id}").json()["messages"] == []
        assert (
            client.post(
                f"/api/v1/sessions/{id}/files", files={"file": ("x.doc", b"bad")}
            ).status_code
            == 415
        )
        assert (
            client.post(f"/api/v1/sessions/{id}/messages", json={"content": " "}).status_code
            == 422
        )


def test_message_accepts_no_documents():
    assert MessageCreate(client_message_id="m1", content="你好").file_ids == []


@pytest.mark.parametrize("updates", [{"content": "  "}, {"extra": True}, {"content": "x" * 12001}])
def test_invalid_message_is_rejected(updates):
    with pytest.raises(ValidationError):
        MessageCreate.model_validate({"client_message_id": "m1", "content": "你好"} | updates)


@pytest.mark.parametrize(
    "filename,content,code",
    [
        ("x.doc", b"x", "UNSUPPORTED_DOCUMENT_TYPE"),
        ("x.docx", b"broken", "INVALID_DOCX"),
        ("x.docx", b"", "EMPTY_DOCUMENT"),
    ],
)
def test_invalid_uploaded_document_rejected(filename, content, code):
    with TestClient(
        create_app(Settings(_env_file=None, llm_model=None, llm_api_key=None))
    ) as client:
        id = client.post("/api/v1/sessions").json()["session_id"]
        response = client.post(
            f"/api/v1/sessions/{id}/files", files={"file": (filename, content)}
        )
        assert response.status_code in {415, 422}
        assert response.json()["error"]["code"] == code
