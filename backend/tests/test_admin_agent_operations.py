import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.infrastructure.database import BaseDatabase
from app.main import create_app
from app.schemas.conversation_turn import ConversationTurnResult


def _app(monkeypatch, **settings):
    entered, release = asyncio.Event(), asyncio.Event()

    class Conversation:
        async def invoke(self, payload, context):
            if payload["message"]["content"] == "先占用执行额度":
                entered.set()
                await release.wait()
            return ConversationTurnResult(
                reply="会话回复", assistant_message_id=payload["assistant_message_id"],
                assistant_sequence=payload["assistant_sequence"], checkpoint_id=str(uuid4()),
            )

    class Review:
        async def invoke(self, payload, context):
            return "# 审核报告"

    def build_registry(*args, registry, **kwargs):
        registry.register("conversation_assistant", Conversation())
        registry.register("institution_review", Review())

    monkeypatch.setattr("app.main.build_agent_registry", build_registry)
    application = create_app(Settings(
        _env_file=None, llm_model="fixture", llm_api_key="fixture", **settings,
    ))
    return application, entered, release


def _run(client, session_id, message_id, text):
    return client.post(f"/api/v1/sessions/{session_id}/messages", json={
        "client_message_id": message_id, "content": text,
    })


def _wait_finished(client, run_id):
    async def wait():
        service = client.app.state.conversation_service
        async with asyncio.timeout(5):
            while service._runs.in_progress(run_id):
                await asyncio.sleep(0.01)

    client.portal.call(wait)


def test_agent_stop_rejects_queued_runs_but_preserves_started_runs(monkeypatch):
    app, entered, release = _app(monkeypatch, conversation_concurrency=1)
    with TestClient(app) as client:
        session_url = "/api/v1/sessions"
        one, two = (client.post(session_url).json()["session_id"] for _ in range(2))
        first = _run(client, one, "one", "先占用执行额度")
        assert first.status_code == 202
        client.portal.call(entered.wait)
        try:
            second = _run(client, two, "two", "审核资料不能出现在监控响应中")
            assert second.status_code == 202
            assert second.json()["status"] == "queued"

            stop_url = "/api/v1/admin/agents/conversation_assistant"
            disabled = client.patch(stop_url, json={"enabled": False})
            assert disabled.status_code == 200
            assert disabled.json()["enabled"] is False
            assert client.patch(stop_url, json={"enabled": False}).json() == disabled.json()
            public = {a["agent_id"]: a for a in client.get("/api/v1/agents").json()}
            assert public["conversation_assistant"]["enabled"] is False
            admin = {a["agent_id"]: a for a in client.get("/api/v1/admin/agents").json()}
            assert admin["conversation_assistant"] == disabled.json()

            rejected = _run(client, two, "new", "不得入队")
            assert rejected.status_code == 409
            assert rejected.json()["error"]["code"] == "AGENT_DISABLED"
            repeated = _run(client, two, "two", "审核资料不能出现在监控响应中")
            assert repeated.status_code == 202
            assert repeated.json()["run_id"] == second.json()["run_id"]
        finally:
            client.portal.call(release.set)

        queued_id = second.json()["run_id"]
        _wait_finished(client, queued_id)
        queued = client.get(f"{session_url}/{two}/runs/{queued_id}").json()
        assert queued["status"] == "failed"
        assert queued["error"]["code"] == "AGENT_DISABLED"
        run_id = first.json()["run_id"]
        _wait_finished(client, run_id)
        assert client.get(f"{session_url}/{one}/runs/{run_id}").json()["status"] == "succeeded"
        session = client.get(f"{session_url}/{two}").json()
        assert [message["content"] for message in session["messages"]] == [
            "审核资料不能出现在监控响应中", "该智能体已停用",
        ]

        result = client.get(
            "/api/v1/admin/monitoring/invocations",
            params={"session_id": one, "run_id": run_id, "status": "succeeded"},
        )
        assert result.status_code == 200
        assert "审核资料" not in result.text and "会话回复" not in result.text
        item, = result.json()["items"]
        assert item["entry"] == "conversation"
        assert item["request_id"] == first.headers["X-Request-ID"]
        assert item["duration_ms"] >= 0

        assert client.delete(f"{session_url}/{one}").status_code == 204
        item_url = f"/api/v1/admin/monitoring/invocations/{item['invocation_id']}"
        assert client.get(item_url).status_code == 404

        async def audit_changes():
            store = BaseDatabase(client.app.state.database)
            return await store.fetch(
                "SELECT target_type,target_id,changes FROM admin_audit_events "
                "WHERE action='agent.enabled.update'"
            )

        event, = client.portal.call(audit_changes)
        assert event["target_type"] == "agent"
        assert event["target_id"] == "conversation_assistant"
        assert json.loads(event["changes"]) == {"enabled": {"from": True, "to": False}}


def test_review_admission_and_monitoring_pagination(monkeypatch, docx_bytes_factory):
    app, _, _ = _app(monkeypatch)
    with TestClient(app) as client:
        agent_url = "/api/v1/admin/agents/institution_review"
        review_url = "/api/v1/reviews"
        request_fields = {"review_mode": "standard_document"}
        invalid_docx = {role: ("制度.docx", b"not a docx") for role in ("file", "standard_file")}
        assert client.patch(agent_url, json={"enabled": False}).status_code == 200
        disabled = client.post(review_url, data=request_fields, files=invalid_docx)
        assert disabled.status_code == 409
        assert disabled.json()["error"]["code"] == "AGENT_DISABLED"
        assert client.patch(agent_url, json={"enabled": True}).status_code == 200

        docx = docx_bytes_factory(body="监控不得包含草稿内容")
        files = {role: ("不得记录文件名.docx", docx) for role in ("file", "standard_file")}
        review_request_ids = []
        for _ in range(2):
            response = client.post(review_url, data=request_fields, files=files)
            assert response.status_code == 200
            review_request_ids.append(response.headers["X-Request-ID"])

        overview = client.get("/api/v1/admin/monitoring/overview").json()
        assert overview["succeeded"] == overview["total"] == 2
        assert overview["running"] == 0
        assert overview["observer_configured"] is False
        list_url = "/api/v1/admin/monitoring/invocations"
        first_page = client.get(list_url, params={"entry": "review", "limit": 1}).json()
        second_page = client.get(list_url, params={
            "entry": "review", "limit": 1, "cursor": first_page["next_cursor"],
        }).json()
        assert second_page["next_cursor"] is None
        assert [page["items"][0]["request_id"] for page in (second_page, first_page)] == (
            review_request_ids
        )
        newest = first_page["items"][0]
        details = client.get(f"{list_url}/{newest['invocation_id']}")
        assert details.json() == newest
        assert "不得记录" not in details.text and "草稿内容" not in details.text
        assert newest["session_id"] is None and newest["run_id"] is None
        assert client.get(list_url, params={"cursor": "bad cursor"}).status_code == 422


def test_startup_interrupts_stale_invocations(postgres_target):
    dsn, schema = postgres_target
    invocation_id = uuid4()

    async def create_stale_invocation():
        settings = Settings(_env_file=None, database_url=dsn)
        async with BaseDatabase.maintenance(settings, schema=schema) as db:
            await db.execute(
                "INSERT INTO agent_invocations(invocation_id,agent_id,entry,status,started_at) "
                "VALUES($1,'institution_review','review','running',clock_timestamp())",
                invocation_id,
            )

    asyncio.run(create_stale_invocation())
    with TestClient(create_app(Settings(_env_file=None))) as client:
        response = client.get(f"/api/v1/admin/monitoring/invocations/{invocation_id}")
        assert response.status_code == 200
        record = response.json()
        assert record["status"] == "interrupted"
        assert record["error_code"] == "AGENT_INVOCATION_INTERRUPTED"
        assert record["finished_at"] is not None


def test_overview_uses_a_time_window_and_excludes_cancellation_from_rate_and_p95():
    with TestClient(create_app(Settings(_env_file=None))) as client:
        now = datetime.now(UTC)
        recent = now - timedelta(minutes=1)
        older = now - timedelta(days=2)

        async def insert_invocations():
            store = BaseDatabase(client.app.state.database)
            parent_id = uuid4()
            entries = [
                (parent_id, None, "succeeded", None, recent, 100),
                (uuid4(), parent_id, "failed", "AGENT_EXECUTION_FAILED", recent, 300),
                (uuid4(), None, "cancelled", None, recent, 10_000),
                (uuid4(), None, "interrupted", "AGENT_INVOCATION_INTERRUPTED", recent, 10_000),
                (uuid4(), None, "succeeded", None, older, 500),
            ]
            async with store.transaction(write=True) as tx:
                for invocation_id, parent, status, code, started, duration in entries:
                    await tx.execute(
                        """INSERT INTO agent_invocations (
                            invocation_id, parent_invocation_id, agent_id, model_id, entry,
                            status, error_code, started_at, finished_at
                        ) VALUES ($1,$2,'institution_review','default',$3,$4,$5,$6,$7)""",
                        invocation_id, parent, "child" if parent else "review", status, code,
                        started, started + timedelta(milliseconds=duration),
                    )
            return entries[-1][0]

        older_id = client.portal.call(insert_invocations)
        overview_url = "/api/v1/admin/monitoring/overview"
        response = client.get(overview_url)
        assert response.status_code == 200
        overview = response.json()
        assert overview["total"] == 4
        assert overview["root_count"] == 3 and overview["child_count"] == 1
        assert overview["success_rate"] == 0.5
        assert overview["p95_duration_ms"] == 290
        assert {row["error_code"]: row["count"] for row in overview["errors"]} == {
            "AGENT_EXECUTION_FAILED": 1, "AGENT_INVOCATION_INTERRUPTED": 1,
        }

        window = {"from": older.isoformat(), "to": recent.isoformat(), "model_id": "default"}
        filtered = client.get(overview_url, params=window)
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 1
        assert filtered.json()["success_rate"] == 1
        assert filtered.json()["p95_duration_ms"] == 500
        invalid = client.get(overview_url, params={"from": window["to"], "to": window["from"]})
        assert invalid.status_code == 422

        response = client.get(
            "/api/v1/admin/monitoring/invocations", params={"invocation_id": str(older_id)},
        )
        item, = response.json()["items"]
        assert item["invocation_id"] == str(older_id)
