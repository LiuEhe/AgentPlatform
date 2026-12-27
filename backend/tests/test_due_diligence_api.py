"""Exercise the case API, workbench run transaction and protected downloads."""

import asyncio
import json
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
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
        "customer_manager": "李经理",
        "loan_type": "流动资金贷款",
    }
    response = client.post(PREFIX, json=payload)
    assert response.status_code == 201, response.text
    assert client.post(PREFIX, json=payload).json()["id"] == response.json()["id"]
    assert client.post(PREFIX, json={**payload, "amount_wan": "1"}).status_code == 409
    return response.json()["id"]


def test_credit_report_subject_review_and_export(fake_model_factory, monkeypatch):
    def reject_credit(schema, messages):
        raise AssertionError("credit report must not go to the general model")

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(reject_credit))
    settings = Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model")
    with TestClient(create_app(settings)) as client:
        case_id = _create_case(client)
        path = f"{PREFIX}/{case_id}"
        content = (
            "企业信用报告\n主体名称：示例制造有限公司\n报告日期：2025-12-31\n"
            "数据截至日：2025-12-31\n"
            "账户编号：A000001 贷款余额：120万元 当前逾期金额：800元"
        )
        doc = client.post(
            path + "/materials",
            files={"file": ("报告.docx", _document(content))},
            data={"type_id": "M21"},
        )
        assert doc.status_code == 201
        mid = doc.json()["id"]

        def run(revision, action="recognize"):
            body = dict(revision=revision, action=action, client_request_id=str(uuid4()))
            if action == "retry":
                body["material_ids"] = [mid]
            result = await_result(client, case_id, client.post(path + "/runs", json=body))
            assert result["status"] == "succeeded", result
            return client.get(path).json()

        current = run(1)

        def subject():
            return current["modules"]["credit_report"]["subjects"][0]

        sid = subject()["id"]

        def save(kind, **fields):
            response = client.patch(
                path + "/draft",
                json=dict(
                    revision=current["revision"],
                    review_actions=[dict(kind="credit_" + kind, subject_id=sid, **fields)],
                ),
            )
            assert response.status_code == 200, response.text
            return response.json()

        assert not subject()["authorized"]
        assert not any("A000001" in str(x) for x in current["evidence"])
        current = save(
            "authorize",
            reference="TEST01",
            agency="示例银行",
            scope="本次申请",
            purpose="授信",
            opinion="核实归档",
            since="2020-01-01",
            until="2099-12-31",
        )
        assert subject()["metrics"]["balance"] == "1200000.00"
        current = run(current["revision"], "retry")
        before = current["revision"]
        query = dict(revision=before, kind="credit_risks", subject_id=sid)
        page = client.post(path + "/review-items", json=query).json()
        risk = page["items"][0]
        assert risk["state"] == "pending"

        def download():
            response = client.post(
                path + "/reports",
                json=dict(revision=current["revision"], client_request_id=str(uuid4())),
            )
            assert response.status_code == 200
            return Document(BytesIO(response.content)).element.xml

        assert "高风险·待复核" in download()
        current = save(
            "review_risks",
            items=[dict(id=risk["id"], basis_version=risk["basis_version"])],
            opinion="已调阅回执",
        )
        assert "已调阅回执" in download()
        assert client.post(path + "/review-items", json=query).status_code == 409
        current = save("revoke")
        assert "已调阅回执" not in download()
        assert not subject()["metrics"]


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
            url,
            files={"file": ("新执照.docx", _document("新版营业执照"))},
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
        assert case["draft"]["values"]["统一社会信用代码"] == "91440101MA00000018"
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
                    "customer_manager": "李经理",
                    "loan_type": "流动资金贷款",
                    "revision": 1,
                },
            ).status_code
            == 409
        )
        confirmation = {"revision": case["revision"], "client_request_id": str(uuid4())}
        report = client.post(path + "/reports", json=confirmation)
        assert report.status_code == 200
        assert "91440101MA00000018" in Document(BytesIO(report.content)).element.xml
        assert (
            client.delete(f"/api/v1/sessions/{case_id}?agent_id=due_diligence").status_code == 204
        )
        assert client.get(path).status_code == 404


def test_save_draft_and_download_without_recognition():
    with TestClient(create_app(Settings(_env_file=None))) as client:
        path = PREFIX + "/" + _create_case(client)
        case = client.get(path).json()
        draft = case["draft"]
        assert draft["values"]["主办调查人"] == "李经理"
        assert "风险分析" not in draft["values"]
        assert len(case["layout"]["slots"]) == 336
        revision = case["revision"]

        def save(changes):
            return client.patch(path + "/draft", json={"changes": changes, "revision": revision})

        assert save({"未知": "1"}).status_code == 422
        assert save({"资产总计（本期）": "无效数字"}).status_code == 422
        assert save({"is_续贷": "未知"}).status_code == 422
        assert save({"生产环境照片": str(uuid4())}).status_code == 422
        changes = {
            "主办调查人": "",
            "风险分析": "人工\n复核",
            "is_续贷": "1",
            "负债合计（本期）": "25",
            "资产总计（本期）": "100",
        }
        response = save(changes)
        assert response.status_code == 200, response.text
        assert save(changes).status_code == 409
        saved = client.get(path).json()
        assert saved["draft"]["manual"] == changes
        assert saved["draft"]["values"]["资产负债率"] == "25.00%"
        request = {"revision": revision, "client_request_id": str(uuid4())}
        assert client.post(path + "/reports", json=request).status_code == 409
        revision = saved["revision"]
        request["revision"] = revision
        word = client.post(path + "/reports", json=request)
        assert word.status_code == 200
        xml = Document(BytesIO(word.content)).element.xml
        assert "人工" in xml and "☑" in xml and "李经理" not in xml
        assert save({"主办调查人": None}).json()["draft"]["values"]["主办调查人"] == "李经理"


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


def test_enabled_material_types_and_manager():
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
            "授信申请与审批材料",
            "司法及公共风险查询",
            "用电信息",
            "用水信息",
            "经营发票",
            "购销合同",
            "房产证",
            "车产证",
            "银行流水",
            "增值税发票",
            "开票明细",
            "完税证明",
            "纳税申报资料",
            "征信报告",
            "征信查询授权材料",
            "房租信息",
            "财务报表",
            "现金流量表",
            "审计报告",
            "财务报表附注",
            "现场调查影像",
        ]
        assert "M24" in case["material_types"] and "M24" not in case["selectable_material_types"]
        assert "credit_lookup" not in case
        material = {"file": ("调查报告.docx", _document("调查审批报告"))}
        disabled = client.post(path + "/materials", files=material, data={"type_id": "M24"})
        assert disabled.status_code == 422
        uploaded = client.post(path + "/materials", files=material)
        assert uploaded.status_code == 201
        url = path + "/materials/" + uploaded.json()["id"]
        assert client.patch(url, json={"revision": 1, "type_id": "M24"}).status_code == 422
        assert client.patch(url, json={"revision": 1, "type_id": "M39"}).status_code == 200
        changed = client.patch(
            path,
            json={
                "revision": 2,
                "company_name": "合成客户甲",
                "amount_wan": "45.25",
                "customer_manager": "张经理",
                "loan_type": "流动资金贷款",
            },
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["draft"]["values"]["主办调查人"] == "张经理"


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
        _env_file=None,
        llm_api_key="test-key",
        llm_model="test-model",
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
        assert case["draft"]["values"]["实际控制人"] == controller
        assert case["draft"]["references"]["实际控制人"]
        response = client.patch(
            path + "/draft",
            json={"revision": case["revision"], "changes": {"实际控制人": "人工修订"}},
        )
        assert response.status_code == 200
        rerun = client.post(
            path + "/runs",
            json={
                "action": "recognize",
                "revision": response.json()["revision"],
                "client_request_id": str(uuid4()),
                "model_id": "local",
            },
        )
        assert await_result(client, case_id, rerun)["status"] == "succeeded"
        assert len(calls) == 4
        draft = client.get(path).json()["draft"]
        assert draft["manual"]["实际控制人"] == "人工修订"
        assert draft["automatic"]["实际控制人"] == controller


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


@pytest.mark.parametrize("suffix", ["jpg", "jpeg", "png"])
def test_draft_photo_export_and_removal(suffix):
    from PIL import Image

    stream = BytesIO()
    Image.new("RGB", (80, 60), "blue").save(stream, "PNG" if suffix == "png" else "JPEG")
    with TestClient(create_app(Settings(_env_file=None))) as client:
        path = PREFIX + "/" + _create_case(client)
        upload = client.post(
            path + "/materials",
            data={"type_id": "M51"},
            files={"file": (f"现场.{suffix}", stream.getvalue())},
        )
        assert upload.status_code == 201, upload.text
        assert upload.json()["suffix"] == suffix
        url = path + "/materials/" + upload.json()["id"]
        assert client.get(url + "/original").content == stream.getvalue()
        assert client.get(url + "/preview").json()["blocks"] == []
        counts = []
        for revision, mid in enumerate([upload.json()["id"], ""], start=1):
            saved = client.patch(
                path + "/draft", json={"revision": revision, "changes": {"厂区概览照片": mid}}
            )
            assert saved.status_code == 200, saved.text
            doc = client.post(
                path + "/reports",
                json={"client_request_id": str(uuid4()), "revision": revision + 1},
            )
            assert doc.status_code == 200, doc.text[:100]
            counts.append(len(Document(BytesIO(doc.content)).inline_shapes))
        assert counts[0] == counts[1] + 1


def test_ai_only_refresh_preserves_edits_and_invalidates_changed_metrics(
    monkeypatch, fake_model_factory
):
    calls = []

    async def model(schema, messages):
        payload = json.loads(messages[-1][1])
        calls.append(schema.__name__)
        paragraphs = []
        for key, metrics in payload.items():
            ref = next((item["id"] for item in metrics if item["label"] == "资产负债率"), None)
            if ref:
                paragraphs.append({"chapter": key, "text": "关注杠杆水平{{" + ref + "}}"})
        return schema(paragraphs=paragraphs)

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(model))
    settings = Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model")
    with TestClient(create_app(settings)) as client:
        sid = _create_case(client)
        path = PREFIX + "/" + sid

        def patch(revision, changes):
            response = client.patch(
                path + "/draft", json={"revision": revision, "changes": changes}
            )
            assert response.status_code == 200, response.text
            return response.json()["draft"]

        def analyze(revision):
            reply = client.post(
                path + "/runs",
                json={"client_request_id": str(uuid4()), "revision": revision, "action": "analyze"},
            )
            assert await_result(client, sid, reply)["status"] == "succeeded"
            return client.get(path).json()["draft"]

        key = "财务经营状况整体评价"
        patch(0, {"资产总计（本期）": "100", "负债合计（本期）": "20", "风险分析": "人工风险说明"})
        assert not calls
        assert "20.00%" in analyze(1)["values"][key]
        updated = patch(2, {"负债合计（本期）": "30"})
        assert key in updated["stale"] and key not in updated["values"]
        assert updated["values"]["资产负债率"] == "30.00%"
        assert calls == ["Commentary"]
        final = analyze(3)
        assert "30.00%" in final["values"][key]
        assert final["values"]["风险分析"] == "人工风险说明"
        assert calls == ["Commentary", "Commentary"]
        assert analyze(4)["values"][key] == final["values"][key]
        assert calls == ["Commentary", "Commentary"]
        cleared = patch(5, {"资产总计（本期）": ""})
        assert "资产负债率" not in cleared["values"]
        assert key in cleared["stale"]


def test_business_case_graph_page_and_locked_allocation(monkeypatch, fake_model_factory):
    async def handler(schema, messages):
        if schema.__name__ == "MaterialExtraction":
            return schema(fields=[])
        return schema(paragraphs=[])

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(handler))
    with TestClient(
        create_app(Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model"))
    ) as client:
        sid = _create_case(client)
        path = f"{PREFIX}/{sid}"
        for kind, body in [
            (
                "M01",
                "购销合同\n供方：示例制造有限公司\n需方：客户甲\n合同号：XS-01\n含税总金额：100万元",
            ),
            (
                "M18",
                "增值税发票\n销售方名称：示例制造有限公司\n购买方名称：客户甲\n发票号码：1234\n开票日期：2025-02-02\n金额：750000\n税额：50000\n合同号：XS-01",
            ),
            (
                "M11",
                "银行流水\n户名：示例制造有限公司\n账号：622500004321\n交易日期\t交易金额\t对方户名\t摘要\n2025-02-01\t600000\t客户甲\t货款",
            ),
        ]:
            response = client.post(
                path + "/materials",
                files={"file": (kind + ".docx", _document(body))},
                data={"type_id": kind},
            )
            assert response.status_code == 201, response.text
        reply = client.post(
            path + "/runs",
            json=dict(action="recognize", revision=3, client_request_id=str(uuid4())),
        )
        outcome = await_result(client, sid, reply)
        assert outcome["status"] == "succeeded", outcome
        case = client.get(path).json()

        def page(kind):
            res = client.post(
                path + "/review-items", json=dict(revision=case["revision"], kind=kind)
            )
            assert res.status_code == 200, res.text
            return res.json()["items"]

        contracts = page("contracts")
        assert contracts[0]["invoiced"] == "800000.00", contracts
        source = next(i for i in page("allocations") if i["source_kind"] == "transaction")
        request = dict(
            revision=case["revision"],
            review_actions=[
                dict(
                    op="business.allocate",
                    source_kind="transaction",
                    source_id=source["id"],
                    source_version=source["version"],
                    allocations=[dict(contract_id=contracts[0]["id"], amount_yuan="600000")],
                    reason="已核对合同与付款人",
                )
            ],
        )
        saved = client.patch(path + "/draft", json=request)
        assert saved.status_code == 200, saved.text
        assert client.patch(path + "/draft", json=request).status_code == 409
        assert (
            client.post(
                path + "/review-items", json=dict(kind="contracts", revision=case["revision"])
            ).status_code
            == 409
        )
        case = client.get(path).json()
        assert case["modules"]["business"]["matched"] == 1
        assert page("contracts")[0]["difference"] == "200000.00"
        entry = page("transactions")[0]
        assert entry["effective"] == entry["allocated"] == "600000.00"


def test_bank_scope_paged_review_and_stale_rejection(monkeypatch, fake_model_factory):
    async def handler(schema, messages):
        return schema(paragraphs=[])

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(handler))
    with TestClient(
        create_app(Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model"))
    ) as client:
        sid = _create_case(client)
        path = f"{PREFIX}/{sid}"
        body = (
            "中国农业银行对账单\n户名：张三\n账号：622999777888555666\n"
            "交易日期\t交易流水号\t交易金额\t对方户名\t摘要\n"
            "2025-01-12\t001\t800\t客户甲\t货款\n"
            "2025-01-14\t002\t900\t客户甲\t货款"
        )
        response = client.post(
            path + "/materials",
            files={"file": ("代收.docx", _document(body))},
            data={"type_id": "M11"},
        )
        assert response.status_code == 201
        reply = client.post(
            path + "/runs",
            json={"action": "recognize", "revision": 1, "client_request_id": str(uuid4())},
        )
        outcome = await_result(client, sid, reply)
        assert outcome["status"] == "succeeded", outcome
        current = client.get(path).json()
        flow = current["modules"]["bank_flow"]
        assert "622999777888555666" not in json.dumps(flow)
        assert flow["income"] == "0.00"
        aid = flow["accounts"][0]["id"]
        action = dict(
            op="bank_flow.select_accounts", account_ids=[aid], personal={aid: "核实经营代收授权"}
        )
        saved = client.patch(
            path + "/draft", json={"revision": current["revision"], "review_actions": [action]}
        )
        assert saved.status_code == 200, saved.text
        revision = saved.json()["revision"]
        query = dict(
            kind="transactions",
            revision=revision,
            page=2,
            size=1,
            search="客户甲",
            minimum="700",
            state="pending",
        )
        page = client.post(path + "/review-items", json=query)
        assert page.status_code == 200, page.text
        assert page.json()["total"] == 2
        item = page.json()["items"][0]
        assert item["number"] == "002" and "622999777888555666" not in page.text
        action = dict(
            op="bank_flow.classify", transaction_ids=[item["id"]], mode="include", reason="已核实"
        )
        payload = dict(revision=revision, review_actions=[action])
        invalid = dict(action, transaction_ids=[item["id"], str(uuid4())])
        assert (
            client.patch(path + "/draft", json=dict(payload, review_actions=[invalid])).status_code
            == 422
        )
        assert client.patch(path + "/draft", json=payload).status_code == 200
        assert client.patch(path + "/draft", json=payload).status_code == 409
        assert client.post(path + "/review-items", json=query).status_code == 409
        flow = client.get(path).json()["modules"]["bank_flow"]
        assert flow["income"] == "900.00" and flow["pending"] == 1
        current = client.get(path).json()
        removed = client.patch(
            path + "/materials/" + item["material_id"],
            json={"revision": current["revision"], "included": False},
        )
        assert removed.status_code == 200, removed.text
        query["revision"] = client.get(path).json()["revision"]
        empty = client.post(path + "/review-items", json=query)
        assert empty.status_code == 200 and empty.json()["total"] == 0


def test_tax_review_preview_commit_and_word(monkeypatch, fake_model_factory):
    async def handler(schema, messages):
        if schema.__name__ == "MaterialExtraction":
            return schema(fields=[])
        return schema(paragraphs=[])

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(handler))
    with TestClient(
        create_app(Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model"))
    ) as client:
        sid = _create_case(client)
        path = f"{PREFIX}/{sid}"
        body = (
            "税收完税证明\n纳税人名称：示例制造有限公司\n"
            "纳税人识别号：91440101MA00000018\n税种：增值税\n"
            "原凭证号：V123\n税款所属期：2025年9月\n"
            "入库日期：2025-10-10\n实缴金额：860000.00"
        )
        response = client.post(
            path + "/materials",
            files={"file": ("完税证明.docx", _document(body))},
            data={"type_id": "M10"},
        )
        assert response.status_code == 201
        reply = client.post(
            path + "/runs",
            json={"action": "recognize", "revision": 1, "client_request_id": str(uuid4())},
        )
        outcome = await_result(client, sid, reply)
        assert outcome["status"] == "succeeded", outcome
        view = client.get(path).json()
        tax = view["modules"]["tax"]
        assert "payments" not in tax and "上年纳税额" not in view["draft"]["values"]
        selection = dict(tax["selection"], year=2025)
        query = {
            "kind": "payments",
            "revision": view["revision"],
            "selection": json.dumps(selection),
        }
        preview = client.get(path + "/review-items", params=query)
        assert preview.status_code == 200, preview.text
        assert preview.json()["items"][0]["number"] == "V123"
        assert client.get(path).json()["revision"] == view["revision"]
        action = dict(
            op="tax.confirm_partial",
            field="上年纳税额",
            selection=selection,
            version=preview.json()["summary"]["version"],
        )
        saved = client.patch(
            path + "/draft", json={"revision": view["revision"], "review_actions": [action]}
        )
        assert saved.status_code == 200, saved.text
        assert client.get(path + "/review-items", params=query).status_code == 409
        current = client.get(path).json()
        assert current["draft"]["values"]["上年纳税额"] == "860000.00元"
        output = client.post(
            path + "/reports",
            json={"revision": current["revision"], "client_request_id": str(uuid4())},
        )
        assert output.status_code == 200
        xml = Document(BytesIO(output.content)).element.xml
        assert "860000.00元" in xml and "资料不全" in xml


def test_financial_scope_review_and_word(monkeypatch, fake_model_factory):
    async def handler(schema, messages):
        if schema.__name__ == "MaterialClassification":
            return schema(type_id="M39")
        if schema.__name__ == "MaterialExtraction":
            return schema(fields=[])
        return schema(paragraphs=[])

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(handler))
    with TestClient(
        create_app(Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model"))
    ) as client:
        sid = _create_case(client)
        path = f"{PREFIX}/{sid}"
        for kind, body in [
            (
                "",
                "企业名称：示例制造有限公司\n报表期间：2025年\n合并利润表\n营业收入：12000万元\n母公司利润表\n营业收入：8200万元\n母公司资产负债表\n资产总计：1000万元\n负债合计：600万元\n所有者权益合计：380万元",
            ),
            (
                "M40",
                "被审计单位：示例制造有限公司\n审计期间：2025年\n母公司利润表\n营业收入：8000万元\n营业成本：6000万元",
            ),
        ]:
            upload = client.post(
                path + "/materials",
                files={"file": (f"报表{kind}.docx", _document(body))},
                data={"type_id": kind} if kind else {},
            )
            assert upload.status_code == 201, upload.text
        reply = client.post(
            path + "/runs",
            json={"action": "recognize", "revision": 2, "client_request_id": str(uuid4())},
        )
        outcome = await_result(client, sid, reply)
        assert outcome["status"] == "succeeded", outcome
        view = client.get(path).json()
        key = "营业收入（本期）"
        assert view["modules"]["finance"]["report_scope"] is None
        assert key not in view["draft"]["values"]

        def save(**values):
            response = client.patch(path + "/draft", json={"revision": view["revision"], **values})
            assert response.status_code == 200, response.text
            view.update(response.json())
            assert client.get(path).json()["draft"] == view["draft"]

        def verify(revenue, rate):
            draft = view["draft"]["values"]
            assert draft[key] == revenue
            assert draft["资产负债率"] == "60.00%"
            assert "20 万元" in draft["风险分析"]
            scopes = view["modules"]["finance"]["scopes"]
            parent = scopes["母公司"]
            assert len(parent["modules"]) == 9
            assert any("200 万元" in x["message"] for x in parent["risks"])
            assert "2025 现金流量表" in parent["missing"]
            assert next(m["value"] for m in parent["metrics"] if m["label"] == "毛利率") == rate
            assert (
                next(m["value"] for m in scopes["合并"]["metrics"] if m["label"] == "营业收入")
                == "120000000.00"
            )

        save(report_scope="母公司")
        verify("8000", "25.00")
        edit = dict(scope="母公司", statement="利润表", period="2025", label="营业收入")
        save(finance_edits=[dict(**edit, operation="set", value="8200")])
        verify("8200", "26.83")
        save(report_scope="合并")
        assert view["draft"]["values"][key] == "12000"
        save(report_scope="母公司")
        verify("8200", "26.83")
        save(changes={key: ""})
        assert view["draft"]["values"][key] == ""
        save(finance_edits=[dict(**edit, operation="reset")])
        verify("8000", "25.00")
        duplicate = client.patch(
            path + "/draft",
            json={
                "revision": view["revision"],
                "changes": {key: "1"},
                "finance_edits": [dict(**edit, operation="clear")],
            },
        )
        assert duplicate.status_code == 422
        report = client.post(
            path + "/reports",
            json={"revision": view["revision"], "client_request_id": str(uuid4())},
        )
        assert report.status_code == 200
        doc = Document(BytesIO(report.content))
        text = " ".join(doc.element.body.itertext())
        assert "8000" in text and "60.00%" in text and "20 万元" in text
        assert "12000" not in text


def test_basic_validation_review_and_export(monkeypatch, fake_model_factory):
    async def handler(schema, messages):
        if schema.__name__ == "MaterialExtraction":
            return schema(fields=[])
        return schema(paragraphs=[])

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(handler))
    with TestClient(
        create_app(Settings(_env_file=None, llm_api_key="test-key", llm_model="test-model"))
    ) as client:
        sid = _create_case(client)
        path = f"{PREFIX}/{sid}"
        docs = {
            "M03": (
                "营业执照\n"
                "名称：示例制造有限公司\n"
                "注册资本：1000万元\n"
                "统一社会信用代码：91440101MA00000018"
            ),
            "M04": (
                "公司章程\n"
                "公司名称：示例制造有限公司\n"
                "注册资本：800万元\n"
                "股东名称：甲乙\n"
                "出资比例：100%\n"
                "认缴出资额：800万元\n"
                "实际控制人：甲乙"
            ),
            "M05": "身份证\n姓名：甲乙\n公民身份号码：110101199001010017\n有效期限：长期",
            "M31": (
                "授信申请书\n"
                "申请人名称：示例制造有限公司\n"
                "申请金额：50万元\n"
                "用途：原料采购\n"
                "审批额度：80万元"
            ),
            "M49": (
                "司法查询\n"
                "查询主体：示例制造有限公司\n"
                "查询范围：全国\n"
                "查询日期：2025-11-30\n"
                "查询结果：未发现涉诉"
            ),
        }
        for kind, body in docs.items():
            response = client.post(
                path + "/materials",
                files={"file": (kind + ".docx", _document(body))},
                data={"type_id": kind},
            )
            assert response.status_code == 201, response.text
        response = client.post(
            path + "/runs",
            json=dict(action="recognize", revision=len(docs), client_request_id=str(uuid4())),
        )
        outcome = await_result(client, sid, response)
        assert outcome["status"] == "succeeded", outcome
        view = client.get(path).json()

        def page(kind, **filters):
            response = client.post(
                path + "/review-items", json=dict(kind=kind, revision=view["revision"], **filters)
            )
            assert response.status_code == 200, response.text
            return response.json()["items"]

        def save(action, item, **extras):
            payload = dict(
                op=action, id=item["id"], version=item["version"], reason="已比照原件", **extras
            )
            return client.patch(
                path + "/draft", json=dict(revision=view["revision"], review_actions=[payload])
            )

        assert len(page("validation_items", size=100)) == 30
        assert "110101199001010017" not in str(view["modules"])
        assert "110101199001010017" not in str(page("basic_evidence"))
        assert page("basic_shareholders")[0]["股东名称"] == "甲乙"
        assert page("basic_judicial")
        facts = view["modules"]["basic_diligence"]["fields"]
        capital = next(f for f in facts if f["key"] == "注册资本")
        assert capital["conflict"] and not capital["value"]
        chosen = next(r for r in capital["options"] if r["value"] == "1000万元")
        assert (
            save(
                "basic.confirm_field", dict(capital, version="a" * 32), evidence_id=chosen["id"]
            ).status_code
            == 409
        )
        response = save("basic.confirm_field", capital, evidence_id=chosen["id"])
        assert response.status_code == 200, response.text
        view = response.json()
        assert view["draft"]["values"]["注册资本"] == "1000万元"
        check = next(r for r in page("validation_items", category="F") if r["code"] == "F01")
        assert check["difference"] == "-47500.00" and check["rate"] == "-9.50"
        assert page("validation_evidence", id=check["id"])
        response = save("validation.confirm", check)
        assert response.status_code == 200, response.text
        view = response.json()
        assert "已比照原件" in view["draft"]["values"]["需求合理性分析"]
        output = client.post(
            path + "/reports", json=dict(revision=view["revision"], client_request_id=str(uuid4()))
        )
        assert output.status_code == 200
        xml = Document(BytesIO(output.content)).element.xml
        assert "已比照原件" in xml and "-47500.00" in xml and "-9.50%" in xml
        response = save("validation.reopen", check)
        assert response.status_code == 200, response.text
        assert "已比照原件" not in response.json()["draft"]["values"].get("需求合理性分析", "")
