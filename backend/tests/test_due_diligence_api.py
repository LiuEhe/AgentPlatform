"""Exercise the case API, workbench run transaction and protected downloads."""

import asyncio
import json
from io import BytesIO
from types import SimpleNamespace
from uuid import UUID, uuid4
from zipfile import ZipFile

from aml_helpers import await_result
from docx import Document
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

PREFIX = "/api/v1/due-diligence/cases"


def _license():
    return _document("营业执照\n名称：示例制造有限公司\n统一社会信用代码：91440101MA00000018")


def _document(text):
    doc = Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def _create_case(client):
    payload = {
        "client_request_id": str(uuid4()),
        "company_name": "示例制造有限公司",
        "amount_wan": "45.25",
        "loan_type": "流动资金贷款",
    }
    response = client.post(PREFIX, json=payload)
    assert response.status_code == 201, response.text
    assert client.post(PREFIX, json=payload).json()["id"] == response.json()["id"]
    assert client.post(PREFIX, json={**payload, "amount_wan": "1"}).status_code == 409
    return response.json()["id"]


def test_removed_material_can_be_uploaded_again_or_used_as_replacement():
    with TestClient(create_app(Settings(_env_file=None))) as client:
        path = f"{PREFIX}/{_create_case(client)}"
        url = path + "/materials"
        files = {"file": ("营业执照.docx", _license())}
        original = client.post(url, files=files).json()
        target = url + "/" + original["id"]
        removed = client.patch(target, json={"revision": 1, "included": False})
        assert removed.status_code == 200 and not removed.json()["included"]
        restored = client.post(url, files=files, data={"type_id": "M03"})
        assert restored.status_code == 200
        item = restored.json()
        assert item["id"] == original["id"] and item["included"]
        assert item["status"] == "pending" and item["type_manual"] and item["type_id"] == "M03"
        assert client.post(url, files=files).status_code == 200
        case = client.get(path).json()
        assert case["revision"] == 3 and len(case["materials"]) == 1
        new = client.post(
            url, files={"file": ("新执照.docx", _document("新版营业执照"))},
            data={"replaces_material_id": original["id"]},
        )
        assert new.status_code == 201
        restored = client.post(url, files=files, data={"replaces_material_id": new.json()["id"]})
        assert restored.status_code == 200 and restored.json()["included"]
        case = client.get(path).json()
        assert case["revision"] == 5
        assert [m["id"] for m in case["materials"] if m["included"]] == [original["id"]]
        assert client.get(target + "/original").content == files["file"][1]


def test_case_recognition_publishes_review_and_confirmed_draft(monkeypatch, fake_model_factory):
    async def model_handler(schema, _):
        if schema.__name__ == "MaterialClassification":
            return schema(type_id="M05")
        return schema.model_validate({"fields": []})

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(model_handler))
    settings = Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model")
    with TestClient(create_app(settings)) as client:
        case_id = _create_case(client)
        path = f"{PREFIX}/{case_id}"
        files = {"file": ("执照.docx", _license(), "application/octet-stream")}
        response = client.post(path + "/materials", files=files, data={"type_id": "M03"})
        assert response.status_code == 201, response.text
        original = response.json()["id"]
        assert client.post(path + "/materials", files=files).status_code == 200
        case = client.get(path).json()
        assert case["revision"] == 1 and len(case["materials"]) == 1
        assert case["materials"][0]["has_recognized_text"] is False
        preview = client.get(path + f"/materials/{original}/preview")
        assert preview.status_code == 200
        assert any("营业执照" in block["text"] for block in preview.json()["blocks"])
        assert client.get(path).json()["revision"] == 1
        identity_document = _document("居民身份证\n姓名：张合成\n证件号码：110101199001010017")
        identity = client.post(
            path + "/materials", files={"file": ("合成证件.docx", identity_document)}
        )
        assert identity.status_code == 201, identity.text
        identity_id = identity.json()["id"]
        operation = {"action": "recognize", "revision": 2, "client_request_id": str(uuid4())}
        result = await_result(client, case_id, client.post(path + "/runs", json=operation))
        assert result["status"] == "succeeded", result
        same = client.post(path + "/runs", json=operation)
        assert same.status_code == 202 and same.json()["run_id"] == result["run_id"]
        case = client.get(path).json()
        assert case["active_run_id"] is None
        assert case["phase"] == "review"
        assert case["materials"][0]["status"] == "complete"
        assert case["materials"][0]["has_recognized_text"] is True
        assert case["draft_ready"] and not case["formal_ready"]
        assert any(
            issue["code"] == "SUBJECT_UNVERIFIED" and issue.get("material_id") == identity_id
            for issue in case["issues"]
        )
        identity_evidence = [
            item for item in case["evidence"] if item["material_id"] == identity_id
        ]
        assert identity_evidence and all(not item["reviewable"] for item in identity_evidence)
        preview = client.get(path + f"/materials/{original}/preview")
        assert preview.status_code == 200 and preview.json()["blocks"]
        assert client.get(path + f"/materials/{uuid4()}/original").status_code == 404
        assert (
            client.patch(
                path,
                json={
                    "company_name": "新名称有限公司",
                    "amount_wan": "50",
                    "loan_type": "流动资金贷款",
                    "revision": 1,
                },
            ).status_code
            == 409
        )
        confirmation = {
            "kind": "formal",
            "revision": case["revision"],
            "client_request_id": str(uuid4()),
            "reviewed": True,
        }
        assert client.post(path + "/reports", json=confirmation).status_code == 409
        confirmation["kind"] = "draft"
        report = client.post(path + "/reports", json=confirmation)
        assert report.status_code == 201, report.text
        assert client.post(path + "/reports", json=confirmation).status_code == 200
        bundle = client.get(path + "/reports/1/bundle")
        assert bundle.status_code == 200
        with ZipFile(BytesIO(bundle.content)) as archive:
            assert {"business.docx", "provenance.docx", "evidence.json"} <= set(archive.namelist())
            [source] = [name for name in archive.namelist() if name.startswith("originals/")]
            assert archive.read(source) == files["file"][1]
        assert (
            client.delete(f"/api/v1/sessions/{case_id}?agent_id=due_diligence").status_code == 204
        )
        assert client.get(path).status_code == 404


def test_collecting_case_can_save_manual_fields_together_and_download_partial_word():
    settings = Settings(_env_file=None, due_diligence_template_dir="no-bank-templates")
    with TestClient(create_app(settings)) as client:
        case_id = _create_case(client)
        path = f"{PREFIX}/{case_id}"
        case = client.get(path).json()
        assert case["draft_ready"]
        initial = client.post(
            path + "/reports",
            json={
                "kind": "draft",
                "revision": case["revision"],
                "reviewed": True,
                "client_request_id": str(uuid4()),
            },
        )
        assert initial.status_code == 201, initial.text
        first = client.get(path + "/reports/1/business")
        assert first.status_code == 200
        assert not any("调查信息" in p.text for p in Document(BytesIO(first.content)).paragraphs)
        case = client.get(path).json()
        payload = {
            "revision": case["revision"],
            "fields": [
                {"field_key": "授信用途_借款人申请", "value": "采购包装材料", "evidence_ids": []},
                {"field_key": "期限_借款人申请", "value": "12个月", "evidence_ids": []},
            ],
        }
        updated = client.patch(path + "/review", json=payload)
        assert updated.status_code == 200, updated.text
        case = client.get(path).json()
        assert case["revision"] == payload["revision"] + 1
        assert case["phase"] == "collecting"
        assert not case["formal_ready"]
        confirmation = {
            "kind": "formal",
            "revision": case["revision"],
            "reviewed": True,
            "client_request_id": str(uuid4()),
        }
        assert client.post(path + "/reports", json=confirmation).status_code == 409
        confirmation["kind"] = "draft"
        generated = client.post(path + "/reports", json=confirmation)
        assert generated.status_code == 201, generated.text
        word = client.get(path + "/reports/2/business")
        assert word.status_code == 200
        text = "\n".join(p.text for p in Document(BytesIO(word.content)).paragraphs)
        for expected in (
            "授信尽调报告（草稿）",
            "示例制造有限公司",
            "采购包装材料",
            "12个月",
            "手工填写",
        ):
            assert expected in text
        assert "利率" not in text
        assert client.get(path).json()["phase"] == "collecting"


def test_generic_case_writes_and_invalid_file_are_rejected():
    with TestClient(create_app(Settings(_env_file=None))) as client:
        assert client.post("/api/v1/sessions?agent_id=due_diligence").status_code == 422
        case_id = _create_case(client)
        assert (
            client.post(
                f"/api/v1/sessions/{case_id}/files",
                files={
                    "file": ("执照.docx", _license(), "application/octet-stream"),
                },
            ).status_code
            == 422
        )
        invalid = client.post(
            f"{PREFIX}/{case_id}/materials",
            files={
                "file": ("假图片.jpg", b"fake", "image/jpeg"),
            },
        )
        assert invalid.status_code == 415


def test_enabled_material_types_and_mock_credit_are_available_by_case_name():
    with TestClient(create_app(Settings(_env_file=None))) as client:
        case_id = _create_case(client)
        path = f"{PREFIX}/{case_id}"
        case = client.get(path).json()
        supported = [case["material_types"][code] for code in case["selectable_material_types"]]
        assert supported == [
            "身份证",
            "户口本",
            "结婚证",
            "营业执照",
            "公司章程",
            "用电信息",
            "用水信息",
            "经营发票",
            "购销合同",
            "房产证",
            "车产证",
            "银行流水",
            "增值税",
            "完税证明",
            "征信报告",
            "房租信息",
            "财务报表",
        ]
        assert "M31" in case["material_types"] and "M31" not in case["selectable_material_types"]
        credit = case["credit_lookup"]
        assert credit["source"] == "mock" and credit["subject_name"] == case["company_name"]
        assert credit["ownership"]["actual_controller"].startswith("示例")
        assert len(credit["ownership"]["shareholders"]) == 2
        assert credit["accounts"] and not case["fields"] and not case["formal_ready"]
        material = {"file": ("调查报告.docx", _document("调查审批报告"))}
        disabled = client.post(path + "/materials", files=material, data={"type_id": "M31"})
        assert disabled.status_code == 422
        uploaded = client.post(path + "/materials", files=material)
        assert uploaded.status_code == 201
        url = path + "/materials/" + uploaded.json()["id"]
        assert client.patch(url, json={"revision": 1, "type_id": "M31"}).status_code == 422
        assert client.patch(url, json={"revision": 1, "type_id": "M39"}).status_code == 200
        changed = client.patch(
            path,
            json={
                "revision": 2,
                "company_name": "合成客户甲",
                "amount_wan": "45.25",
                "loan_type": "流动资金贷款",
            },
        )
        assert changed.status_code == 200, changed.text
        updated = client.get(path).json()["credit_lookup"]
        assert updated == {**credit, "subject_name": "合成客户甲"}


def test_semantic_charter_fields_are_available_for_review(monkeypatch, fake_model_factory):
    calls = []
    company = "示例制造有限公司"
    controller = "张合成"
    expected_fields = ("公司名称", "股东名称", "出资比例", "实际控制人")

    async def extract(schema, messages):
        payload = json.loads(messages[-1][1])
        calls.append(payload)
        if schema.__name__ == "MaterialClassification":
            return schema(type_id="M04")
        values = (company, controller, "60%", controller)
        header, ownership, control = payload["blocks"]
        return schema.model_validate(
            {
                "fields": [
                    {"field": field, "value": value, "ref": row["ref"], "quote": row["text"]}
                    for field, value, row in zip(
                        expected_fields,
                        values,
                        (header, ownership, ownership, control),
                        strict=True,
                    )
                ]
            }
        )

    class StructuredModel(fake_model_factory):
        def with_structured_output(self, schema, **options):
            async def invoke(messages, config):
                assert config["callbacks"] == []
                return await extract(schema, messages)

            return SimpleNamespace(ainvoke=invoke)

    def build(config):
        if config.llm_model == "qwen3.5:9b":
            assert config.llm_base_url == "http://127.0.0.1:11434/v1"
            assert config.llm_api_key == "ollama"
            return StructuredModel()
        return fake_model_factory()

    monkeypatch.setattr("app.main.create_llm_service", build)
    settings = Settings(
        _env_file=None, llm_api_key="test-key", llm_model="test-model",
        llm_models=[{"id": "local", "model": "qwen3.5:9b", "label": "本地", "provider": "ollama"}],
    )
    with TestClient(create_app(settings)) as client:
        case_id = _create_case(client)
        path = f"{PREFIX}/{case_id}"
        content = _document(
            f"{company}章程\n股东为{controller}，持股比例为60%。\n实际控制人由{controller}担任。"
        )
        uploaded = client.post(path + "/materials", files={"file": ("非标准章程.docx", content)})
        assert uploaded.status_code == 201, uploaded.text
        accepted = client.post(
            path + "/runs",
            json={
                "action": "recognize",
                "model_id": "local",
                "revision": 1,
                "client_request_id": str(uuid4()),
            },
        )
        assert await_result(client, case_id, accepted)["status"] == "succeeded"
        case = client.get(path).json()
        assert "type_options" in calls[0] and calls[1]["type_hint"] == "M04"
        assert len(calls) == 2, [
            (row["type_id"], row["status"], row["error"]) for row in case["materials"]
        ]
        assert company in json.dumps(calls, ensure_ascii=False)
        assert controller in json.dumps(calls, ensure_ascii=False)
        candidate = case["fields"]["实际控制人"]
        assert candidate["value"] == controller and candidate["source"] == "model"
        assert not candidate["confirmed"]
        response = client.patch(
            path + "/review",
            json={
                "revision": case["revision"],
                "fields": [
                    {
                        "field_key": "实际控制人",
                        "value": controller,
                        "evidence_ids": candidate["evidence_ids"],
                    }
                ],
            },
        )
        assert response.status_code == 200, response.text
        confirmed = response.json()["fields"]["实际控制人"]
        assert confirmed["confirmed"] and confirmed["evidence_ids"] == candidate["evidence_ids"]
        assert "reason" not in confirmed


def test_recognition_sse_delivers_progress_before_all_materials_finish(
    monkeypatch,
    fake_model_factory,
):
    from app.api.identity.guard import cookie_name
    from app.services.client.due_diligence_material_service import DueDiligenceMaterialService

    connected = asyncio.Event()
    release_second = asyncio.Event()
    parse = DueDiligenceMaterialService.parse

    async def gated_parse(service, case_id, material):
        await (connected if material["file_name"] == "执照.docx" else release_second).wait()
        return await parse(service, case_id, material)

    monkeypatch.setattr(DueDiligenceMaterialService, "parse", gated_parse)
    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory())
    settings = Settings(_env_file=None, llm_model="test-model", llm_api_key="test-key")
    with TestClient(create_app(settings)) as client:
        case_id = _create_case(client)
        path = f"{PREFIX}/{case_id}"
        for name, content in [("执照.docx", _license()), ("章程.docx", _document("公司章程"))]:
            uploaded = client.post(path + "/materials", files={"file": (name, content)})
            assert uploaded.status_code == 201
        accepted = client.post(
            path + "/runs",
            json={
                "action": "recognize",
                "revision": 2,
                "client_request_id": str(uuid4()),
            },
        )
        assert accepted.status_code == 202
        run_id = accepted.json()["run_id"]
        stream = f"/api/v1/sessions/{case_id}/runs/{run_id}/events"
        cookie = cookie_name(settings)
        session_id = client.headers["X-Auth-Session-ID"]
        frames = []

        async def read_events():
            async def send(message):
                if message["type"] == "http.response.start":
                    assert message["status"] == 200
                if message["type"] != "http.response.body":
                    return
                for line in message.get("body", b"").splitlines():
                    if not line.startswith(b"data: "):
                        continue
                    event = json.loads(line[6:])
                    frames.append(event)
                    if event["event"] == "snapshot":
                        connected.set()
                    elif event["run"]["stage"] == "已处理 1/2 份材料":
                        release_second.set()

            incoming = False

            async def receive():
                nonlocal incoming
                if not incoming:
                    incoming = True
                    return {"type": "http.request", "body": b"", "more_body": False}
                await asyncio.Future()

            try:
                async with asyncio.timeout(8):
                    await client.app(
                        {
                            "type": "http",
                            "asgi": {"version": "3.0", "spec_version": "2.4"},
                            "http_version": "1.1",
                            "method": "GET",
                            "scheme": "http",
                            "path": stream,
                            "query_string": f"auth_session_id={session_id}".encode(),
                            "headers": [(b"cookie", f"{cookie}={client.cookies[cookie]}".encode())],
                            "server": ("testserver", 80),
                            "client": ("testclient", 1234),
                        },
                        receive,
                        send,
                    )
            finally:
                connected.set()
                release_second.set()

        client.portal.call(read_events)
        assert any(frame["run"]["stage"] == "已处理 1/2 份材料" for frame in frames)
        assert (frames[-1]["event"], frames[-1]["run"]["status"]) == ("done", "succeeded")


def test_confirmed_formal_report_preserves_original_after_replacement(
    monkeypatch, fake_model_factory
):
    async def classify(schema, messages):
        if schema.__name__ == "MaterialClassification":
            text = json.loads(messages[-1][1])["text"]
            return schema(type_id=next(k for k, v in examples.items() if v == text))
        return schema()

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(classify))
    settings = Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model")
    name = "示例制造有限公司"
    examples = {
        "M03": f"营业执照\n名称：{name}\n统一社会信用代码：91440101MA00000018",
        "M04": f"公司章程\n公司名称：{name}\n实际控制人：张合成\n股东名称：张合成",
        "M05": "居民身份证\n姓名：张合成\n公民身份号码：110101199001010017",
        "M31": (
            f"贷款申请书\n客户名称：{name}\n申请金额：45.25万元\n期限：12个月\n"
            "用途：采购原材料\n利率：3.20%"
        ),
        "M39": f"财务报表\n企业名称：{name}\n报表期间：2025年\n营业收入：36.00万元",
        "M21": f"企业征信报告\n主体名称：{name}\n报告日期：2025-06-30\n征信结论：无逾期记录",
        "M49": (
            f"司法查询回执\n查询主体：{name}\n查询日期：2025-06-30\n"
            "查询范围：全国执行记录\n查询结果：未查询到执行记录"
        ),
    }
    with TestClient(create_app(settings)) as client:
        case_id = _create_case(client)
        path = f"{PREFIX}/{case_id}"
        originals = {}
        for kind, text in examples.items():
            response = client.post(
                path + "/materials",
                data={"type_id": kind} if kind in {"M03", "M04", "M05", "M21"} else {},
                files={"file": (f"{kind}.docx", _document(text), "application/octet-stream")},
            )
            assert response.status_code == 201, response.text
            originals[kind] = response.json()
        result = await_result(
            client,
            case_id,
            client.post(
                path + "/runs",
                json={
                    "action": "recognize",
                    "revision": len(examples),
                    "client_request_id": str(uuid4()),
                },
            ),
        )
        assert result["status"] == "succeeded", result
        review = client.get(path).json()
        assert not review["formal_ready"]
        edits = [
            {
                "field_key": key,
                "value": field["value"],
                "evidence_ids": field["evidence_ids"],
            }
            for key, field in review["fields"].items()
            if field["value"]
        ]
        response = client.patch(
            path + "/review", json={"revision": review["revision"], "fields": edits}
        )
        assert response.status_code == 200, response.text
        reviewed = response.json()
        assert reviewed["formal_ready"], reviewed["issues"]

        async def store_outdated_assessment():
            store = client.app.state.due_diligence_service.store
            async with store.conversations.transaction(write=True) as conn:
                await conn.execute(
                    """UPDATE due_diligence_cases SET result=result || $2::jsonb
                       WHERE session_id=$1""",
                    UUID(case_id),
                    json.dumps(
                        {
                            "formal_ready": False,
                            "issues": [
                                {
                                    "code": "OCR_REVIEW_REQUIRED",
                                    "message": "图像文字尚待人工对照原件",
                                    "material_id": originals["M03"]["id"],
                                    "blocking": True,
                                }
                            ],
                        }
                    ),
                )

        client.portal.call(store_outdated_assessment)
        refreshed = client.get(path).json()
        assert refreshed["revision"] == reviewed["revision"]
        assert refreshed["formal_ready"] and not refreshed["issues"]
        confirmation = {
            "kind": "formal",
            "revision": reviewed["revision"],
            "client_request_id": str(uuid4()),
            "reviewed": True,
        }
        report = client.post(path + "/reports", json=confirmation)
        assert report.status_code == 201, report.text
        exported = client.get(path + "/reports/1/evidence")
        assert exported.status_code == 200 and "credit_lookup" not in exported.json()
        assert "示例银行" not in exported.text
        assert not exported.json()["issues"]
        provenance = client.get(path + "/reports/1/provenance")
        assert provenance.status_code == 200
        paragraphs = [p.text for p in Document(BytesIO(provenance.content)).paragraphs]
        assert "确认来源　人工核验" in paragraphs
        assert "图像文字尚待人工对照原件" not in paragraphs
        original = originals["M03"]
        replacement = client.post(
            path + "/materials",
            data={"type_id": "M03", "replaces_material_id": original["id"]},
            files={
                "file": (
                    "新执照.docx",
                    _document(examples["M03"] + "\n换领日期：2025-08-01"),
                    "application/octet-stream",
                )
            },
        )
        assert replacement.status_code == 201, replacement.text
        updated = client.get(path).json()
        assert updated["phase"] == "collecting" and updated["has_assessment"]
        run = await_result(
            client,
            case_id,
            client.post(
                path + "/runs",
                json={
                    "action": "reassess",
                    "revision": updated["revision"],
                    "client_request_id": str(uuid4()),
                },
            ),
        )
        assert run["status"] == "succeeded", run
        reassessed = client.get(path).json()
        assert reassessed["phase"] == "review"
        assert any(
            item["id"] == replacement.json()["id"] and item["status"] == "complete"
            for item in reassessed["materials"]
        )
        assert client.get(path + "/reports/1/evidence").status_code == 200
        evidence_manifest = client.get(path + "/reports/1/evidence").json()
        manifest_original = next(
            item for item in evidence_manifest["materials"] if item["id"] == original["id"]
        )
        assert manifest_original["sha256"] == original["sha256"]


def test_analysis_detail_pagination_and_review_recompute(monkeypatch, fake_model_factory):
    from openpyxl import Workbook

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory())
    settings = Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model")
    book = Workbook()
    sheet = book.active
    sheet.append(
        ["户名", "交易日期", "账号", "对方名称", "收入金额", "支出金额", "余额", "摘要", "流水号"]
    )
    for n in range(1, 53):
        sheet.append(
            ["示例制造有限公司", "2025-01-01", "123", "合成客户", 10, None, 10 * n, "货款", str(n)]
        )
    data = BytesIO()
    book.save(data)
    with TestClient(create_app(settings)) as client:
        case_id = _create_case(client)
        path = f"{PREFIX}/{case_id}"
        upload = client.post(
            path + "/materials",
            data={"type_id": "M11"},
            files={"file": ("流水.xlsx", data.getvalue())},
        )
        assert upload.status_code == 201
        mid = upload.json()["id"]
        assert (
            client.patch(
                path + f"/materials/{mid}", json={"revision": 1, "extraction_mode": "local"}
            ).status_code
            == 422
        )
        run = client.post(
            path + "/runs",
            json={"action": "recognize", "revision": 1, "client_request_id": str(uuid4())},
        )
        assert await_result(client, case_id, run)["status"] == "succeeded"
        case = client.get(path).json()
        assert not case["evidence"]
        assert case["analysis"]["counts"]["transactions"] == 52
        assert "extraction_mode" not in case["materials"][0]
        revision = case["revision"]
        url = path + f"/details/transactions?revision={revision}"
        page = client.get(url).json()
        assert page["more"] and len(page["items"]) == 50
        assert len(client.get(url + "&offset=50").json()["items"]) == 2
        change = {
            "revision": revision,
            "kind": "transaction",
            "key": page["items"][0]["id"],
            "text": "贷款入账",
        }
        response = client.patch(path + "/analysis", json=change)
        assert response.status_code == 200, response.text
        assert client.get(url).status_code == 409
        assert client.patch(path + "/analysis", json=change).status_code == 409
        updated = client.get(path).json()
        assert any(
            m["label"] == "经营回款金额" and m["value"] == "510.00"
            for m in updated["analysis"]["metrics"]
        )
        question = {
            "revision": updated["revision"],
            "kind": "chapter",
            "key": "主要结算情况",
            "text": "已查看明细",
            "confirmed": True,
        }
        assert client.patch(path + "/analysis", json=question).status_code == 200
        assert any(c["confirmed"] for c in client.get(path).json()["analysis"]["chapters"])
