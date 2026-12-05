"""Exercise the case API, workbench run transaction and protected downloads."""

from io import BytesIO
from uuid import uuid4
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


def test_case_recognition_publishes_review_and_confirmed_draft(monkeypatch, fake_model_factory):
    async def model_handler(schema, _):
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
        operation = {"action": "recognize", "revision": 1, "client_request_id": str(uuid4())}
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
            source = next(name for name in archive.namelist() if name.startswith("originals/"))
            assert archive.read(source) == files["file"][1]
        assert (
            client.delete(f"/api/v1/sessions/{case_id}?agent_id=due_diligence").status_code == 204
        )
        assert client.get(path).status_code == 404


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


def test_confirmed_formal_report_preserves_original_after_replacement(
    monkeypatch, fake_model_factory
):
    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory())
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
                data={"type_id": kind},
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
                "reason": "人工复核原件",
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
        confirmation = {
            "kind": "formal",
            "revision": reviewed["revision"],
            "client_request_id": str(uuid4()),
            "reviewed": True,
        }
        report = client.post(path + "/reports", json=confirmation)
        assert report.status_code == 201, report.text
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
