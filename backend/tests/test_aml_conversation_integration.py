import asyncio
from dataclasses import replace
from io import BytesIO
from threading import Event

from aml_helpers import (
    PREFIX,
    WORKSPACE,
    aml_command,
    aml_settings,
    await_result,
    create_session,
    sample_files,
    submit,
    upload,
)
from docx import Document
from fastapi.testclient import TestClient

from app.main import create_app


def _configure(monkeypatch, fake_model_factory):
    async def handler(schema, _):
        if schema.__name__ == "Extraction":
            return {"facts": []}
        return {"verdict": "no_clear_suspicion", "items": []}

    model = fake_model_factory(handler)
    monkeypatch.setattr("app.main.create_llm_service", lambda _: model)
    return model


def test_aml_review_round_trip_idempotency_stale_draft_export_and_delete(
    monkeypatch, fake_model_factory,
):
    model = _configure(monkeypatch, fake_model_factory)
    with TestClient(create_app(aml_settings())) as client:
        sid = create_session(client)
        ids = [upload(client, sid, *part)["file_id"] for part in sample_files()]
        draft = await_result(client, sid, submit(client, sid, aml_command(), "start", ids))
        assert draft["status"] == "succeeded", draft
        assert "暂未发现明显洗钱嫌疑" in draft["message"]["content"]
        assert "900.00 元" in draft["message"]["content"]
        run_id = draft["run_id"]
        replay = await_result(client, sid, submit(client, sid, aml_command(), "start", ids))
        assert replay["run_id"] == run_id
        assert submit(client, sid, "不同内容", "start", ids).status_code == 409
        reject = f"退回反洗钱审核\n草稿运行ID：{run_id}\n复核意见：补充说明"
        result = await_result(client, sid, submit(client, sid, reject, "reject"))
        assert result["status"] == "succeeded"
        replacement = await_result(
            client, sid, submit(client, sid, "补充反洗钱审核", "supplement", ids),
        )
        assert replacement["status"] == "succeeded"
        obsolete = await_result(client, sid, submit(
            client, sid, f"确认反洗钱审核\n草稿运行ID：{run_id}", "stale",
        ))
        assert obsolete["error"]["code"] == "INVALID_AGENT_INPUT"
        count = len(model.calls)
        final = await_result(client, sid, submit(
            client, sid, f"确认反洗钱审核\n草稿运行ID：{replacement['run_id']}", "accept",
        ))
        assert final["status"] == "succeeded", final
        report = final["message"]["content"]
        assert "反洗钱审核定稿" in report and len(model.calls) == count
        assert "待人工复核" not in report
        word = client.post("/api/v1/documents/export/docx", json={
            "markdown": report, "title": "反洗钱审核定稿",
        })
        assert word.status_code == 200, word.text
        assert "已确认" in "\n".join(
            item.text for item in Document(BytesIO(word.content)).paragraphs
        )
        assert client.delete(f"{PREFIX}/{sid}", params={"agent_id": WORKSPACE}).status_code == 204


def test_aml_rejects_cross_session_material_before_calling_model(monkeypatch, fake_model_factory):
    model = _configure(monkeypatch, fake_model_factory)
    with TestClient(create_app(aml_settings())) as client:
        first, second = create_session(client), create_session(client)
        file_id = upload(client, first, *sample_files()[0])["file_id"]
        response = submit(client, second, aml_command(), "foreign", [file_id])
        assert response.status_code in (404, 422)
        assert not model.calls


def test_aml_saved_draft_can_be_confirmed_after_failed_archive_and_restart(
    monkeypatch, fake_model_factory,
):
    model = _configure(monkeypatch, fake_model_factory)
    with TestClient(create_app(aml_settings())) as client:
        sid = create_session(client)
        ids = [upload(client, sid, *part)["file_id"] for part in sample_files()]
        draft = await_result(client, sid, submit(client, sid, aml_command(), "start", ids))
        assert draft["status"] == "succeeded"
        confirm = f"确认反洗钱审核\n草稿运行ID：{draft['run_id']}"
        store = client.app.state.conversation_service._store
        original_finish = store.finish
        ready = []

        async def reject_archive(owner, session_id, run_id, completion):
            assert completion.memory_checkpoint_id
            ready.append(completion.memory_checkpoint_id)
            return await original_finish(owner, session_id, run_id, replace(
                completion, status="failed", text="归档额度不足",
                error_code="CONVERSATION_CAPACITY", error_message="归档额度不足",
                memory_checkpoint_id=None,
            ))

        monkeypatch.setattr(store, "finish", reject_archive)
        failed = await_result(client, sid, submit(client, sid, confirm, "confirm-failed"))
        assert ready and failed["error"]["code"] == "CONVERSATION_CAPACITY"
        assert "已确认" not in failed["message"]["content"]

    count = len(model.calls)
    with TestClient(create_app(aml_settings())) as restarted:
        accepted = await_result(restarted, sid, submit(restarted, sid, confirm, "confirm-retry"))
        assert accepted["status"] == "succeeded", accepted
        assert draft["run_id"] in accepted["message"]["content"]
        assert len(model.calls) == count


def test_aml_upload_limits_allow_resubmission_in_a_new_session():
    settings = aml_settings().model_copy(update={"max_review_chars": 1000})
    with TestClient(create_app(settings)) as client:
        sid = create_session(client)
        oversized = Document()
        oversized.add_paragraph("超限" * 600)
        buffer = BytesIO()
        oversized.save(buffer)
        response = client.post(f"{PREFIX}/{sid}/files", files={
            "file": ("超限.docx", buffer.getvalue(), "application/octet-stream"),
        })
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "REVIEW_CONTENT_TOO_LONG"
        _, (_, content) = sample_files()
        for index in range(8):
            upload(client, sid, f"尽调-{index}.docx", content)
        response = client.post(f"{PREFIX}/{sid}/files", files={
            "file": ("补件.docx", content, "application/octet-stream"),
        })
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "CONVERSATION_CAPACITY"
        fresh_sid = create_session(client)
        for part in sample_files():
            upload(client, fresh_sid, *part)


def test_cancelled_aml_review_does_not_save_a_draft(monkeypatch, fake_model_factory):
    started = Event()

    async def handler(schema, _):
        if schema.__name__ == "Extraction":
            started.set()
            await asyncio.Future()
        pytest_message = "model advanced beyond blocked extraction"
        raise AssertionError(pytest_message)

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(handler))
    with TestClient(create_app(aml_settings())) as client:
        sid = create_session(client)
        ids = [upload(client, sid, *part)["file_id"] for part in sample_files()]
        pending = submit(client, sid, aml_command(), "cancel", ids)
        assert pending.status_code == 202
        assert started.wait(5)
        rid = pending.json()["run_id"]
        assert client.post(f"{PREFIX}/{sid}/runs/{rid}/cancel").status_code == 202
        result = await_result(client, sid, pending)
        assert result["status"] == "cancelled"
        assert "草稿" not in (result["message"] or {}).get("content", "")
