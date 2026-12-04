import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.client.document_exports import router as exports_router
from app.core.config import Settings
from app.core.errors import AppError, install_error_handlers
from app.core.logging import install_request_logging
from app.core.observability import NullObserver, bind_observation_attributes
from app.infrastructure.conversation.active_runs import ActiveRunRegistry
from app.schemas.conversation import MessageCreate
from app.schemas.conversation_session import SessionRun, SessionSubmission, SubmissionResult
from app.schemas.conversation_turn import TurnDocument
from app.schemas.document_export import ExportedDocument
from app.services.client.conversation_deletion_service import ConversationDeletionService
from app.services.client.conversation_run_service import ConversationRunService
from app.services.client.conversation_upload_service import ConversationUploadService


def test_upload_and_delete_logs_track_session_without_exposing_file_paths(caplog, monkeypatch):
    async def scenario():
        session_id = str(uuid4())
        actor = SimpleNamespace(user=SimpleNamespace(user_id=uuid4()))
        paths = SimpleNamespace(source_path="private-location", content_path="private-content-path")
        store = SimpleNamespace(
            authorize=AsyncMock(),
            read=AsyncMock(return_value=SimpleNamespace(
                active_run_id=None, files=[], summary=SimpleNamespace(agent_id="due_diligence"),
            )),
            add_file=AsyncMock(side_effect=lambda _actor, _session_id, meta: meta),
            inspect_deletion=AsyncMock(return_value=SimpleNamespace(
                agent_id="due_diligence", active_run_id=None, run_ids=(),
            )),
            delete_session=AsyncMock(),
        )
        files = SimpleNamespace(
            stage=Mock(return_value=object()), publish=Mock(return_value=paths),
            discard_staged=Mock(), read_deletion_intent=Mock(return_value=None),
            write_deletion_intent=Mock(return_value=SimpleNamespace(agent_id="due_diligence")),
            discard_session=Mock(), discard_deletion_intent=Mock(),
        )
        active = ActiveRunRegistry(max_bytes=100000)
        upload = ConversationUploadService(
            Settings(_env_file=None), store=store, active_runs=active, files=files,
            check_open=lambda: None,
        )
        document = TurnDocument(id=str(uuid4()), filename="草稿.docx", markdown="private-body")
        monkeypatch.setattr(
            upload, "_parse_upload", AsyncMock(return_value=(document, "docx", None)),
        )
        deletion = ConversationDeletionService(
            store=store, active_runs=active, files=files,
            checkpoints=SimpleNamespace(delete_thread=AsyncMock()),
            check_open=lambda: None, upload_pending=upload.in_progress, run_pending=lambda _: False,
        )

        with bind_observation_attributes({"request_id": "upload-request"}):
            await upload.upload(actor, session_id, r"C:\private-folder\草稿.docx", b"private-file")
        with bind_observation_attributes({"request_id": "delete-request"}):
            await deletion.delete(actor, session_id)
        return session_id

    with caplog.at_level(logging.INFO):
        session_id = asyncio.run(scenario())
    events = [record.getMessage() for record in caplog.records]
    assert len(events) == 4
    assert events[0].startswith("会话附件上传开始 | 文件名='草稿.docx'")
    assert events[1].startswith("会话附件已保存")
    assert events[2].startswith("会话删除开始")
    assert events[3].startswith("会话删除完成")
    assert all(f"会话 ID={session_id}" in event for event in events)
    assert all("请求 ID=upload-request" in event for event in events[:2])
    assert all("请求 ID=delete-request" in event for event in events[2:])
    assert "private-" not in caplog.text


def test_cancelled_run_logs_one_terminal_event_with_the_submit_request_id(caplog):
    async def scenario():
        session_id = str(uuid4())
        actor = SimpleNamespace(user=SimpleNamespace(user_id=uuid4()))
        running = asyncio.Event()
        run = SessionRun(
            run_id=str(uuid4()), request=SessionSubmission("client", "private-message"),
        )

        async def start(*_):
            run.status = "running"
            return run

        async def load_turn(*_, **__):
            running.set()
            await asyncio.Event().wait()

        async def finish(_owner, _session, _run, completion):
            run.status = completion.status
            return run

        store = SimpleNamespace(
            authorize=AsyncMock(), submit=AsyncMock(return_value=SubmissionResult(run, True)),
            start=start, load_turn=load_turn, finish=finish,
            read_run=AsyncMock(return_value=run),
        )
        service = ConversationRunService(
            Settings(_env_file=None), object(), store=store,
            active_runs=ActiveRunRegistry(max_bytes=100000), files=None, checkpoints=None,
            observer=NullObserver(), check_open=lambda: None, upload_pending=lambda _: False,
            is_unavailable=lambda: False, storage_unavailable=lambda: None,
            run_view=lambda run: run,
        )
        with bind_observation_attributes({"request_id": "submit-request"}):
            await service.submit(
                actor, session_id,
                MessageCreate(client_message_id=str(uuid4()), content="private-message"),
            )
        await asyncio.wait_for(running.wait(), 2)
        with bind_observation_attributes({"request_id": "cancel-request"}):
            await service.cancel(actor, session_id, run.run_id)
            await service.cancel(actor, session_id, run.run_id)
        return run.run_id

    with caplog.at_level(logging.INFO):
        run_id = asyncio.run(scenario())
    messages = [record.getMessage() for record in caplog.records]
    assert len(messages) == 4
    assert all(f"运行 ID={run_id}" in message for message in messages)
    assert "会话任务已受理" in messages[0] and "请求 ID=submit-request" in messages[0]
    assert "会话运行开始" in messages[1] and "请求 ID=submit-request" in messages[1]
    assert "会话运行收到取消请求" in messages[2] and "请求 ID=cancel-request" in messages[2]
    assert "会话运行已取消" in messages[3] and "请求 ID=submit-request" in messages[3]
    assert "private-message" not in caplog.text


def test_word_export_logs_share_request_id_and_omit_report_content(caplog):
    app = FastAPI()
    app.state.settings = Settings(_env_file=None)
    convert = AsyncMock(return_value=ExportedDocument(b"docx", "private-title.docx"))
    app.state.document_export_service = SimpleNamespace(export_docx=convert)
    install_request_logging(app)
    install_error_handlers(app)
    app.include_router(exports_router, prefix="/api/v1")

    with TestClient(app) as client, caplog.at_level(logging.INFO):
        url = "/api/v1/documents/export/docx"
        body = {"title": "private-title", "markdown": "private-report"}
        success = client.post(url, json=body)
        convert.side_effect = AppError("DOCUMENT_EXPORT_FAILED", "private-error", 500)
        failure = client.post(url, json=body)

    assert success.status_code == 200 and failure.status_code == 500
    events = [
        record.getMessage() for record in caplog.records
        if record.name == "app.api.client.document_exports"
    ]
    assert len(events) == 4
    assert events[0].startswith("Word 导出开始") and events[1].startswith("Word 文档已生成")
    assert events[2].startswith("Word 导出开始") and events[3].startswith("Word 导出失败")
    assert all(f"请求 ID={success.headers['X-Request-ID']}" in msg for msg in events[:2])
    assert all(f"请求 ID={failure.headers['X-Request-ID']}" in msg for msg in events[2:])
    assert "DOCUMENT_EXPORT_FAILED" in events[3]
    assert "private-" not in caplog.text
