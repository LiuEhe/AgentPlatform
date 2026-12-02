import json
import os
from io import BytesIO
from pathlib import Path

import pytest
from aml_helpers import aml_settings, await_result, create_session, submit, upload
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import create_app

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_AML_SAMPLE_CHECKS") != "1", reason="启用本地合成样本端到端验收",
)
SAMPLES = Path(__file__).parents[3] / "data" / "anti-money-laundering"
CASES = [
    ("001", "00000000000000100101", "2026-01-01", "2026-03-31", 58,
     "137,650.00", "121,537.93", "19,312.07", "suspected"),
    ("002", "00000000000000100102", "2026-04-01", "2026-06-30", 39,
     "29,532.10", "14,100.40", "25,031.70", "no_clear_suspicion"),
    ("003", "00000000000000100103", "2026-05-01", "2026-07-31", 45,
     "105,850.00", "92,681.30", "18,268.70", "suspected"),
    ("004", "00000000000000100104", "2026-03-01", "2026-05-31", 37,
     "43,880.00", "28,124.30", "24,055.70", "insufficient_evidence"),
    ("005", "00000000000000100105", "2026-06-01", "2026-08-31", 39,
     "47,687.21", "12,632.26", "48,854.95", "insufficient_evidence"),
]
LABELS = {
    "suspected": "存在洗钱嫌疑",
    "no_clear_suspicion": "暂未发现明显洗钱嫌疑",
    "insufficient_evidence": "证据不足",
}


@pytest.mark.parametrize(("code", "account", "start", "end", "count", "incoming", "outgoing",
                          "closing", "verdict"), CASES)
def test_five_samples_through_upload_and_registered_agent(
    code, account, start, end, count, incoming, outgoing, closing, verdict,
    monkeypatch, fake_model_factory,
):
    folder = SAMPLES / f"AML-SIM-{code}"
    assert folder.is_dir(), folder
    xlsx, = folder.glob("*.xlsx")
    form, = [found for found in folder.iterdir() if found.suffix in {".docx", ".pdf"}]
    book = load_workbook(xlsx, read_only=True)
    try:
        assert book.active["H4"].value == account
        customer = book.active["J4"].value
    finally:
        book.close()

    async def handler(schema, messages):
        supplied = json.loads(messages[-1][1])
        if schema.__name__ == "Extraction":
            if code == "002":
                facts = []
                for item in supplied:
                    for ref in ("R-040", "R-051", "R-062"):
                        if ref in item["text"] and "报销" in item["text"]:
                            facts.append({
                                "category": "explanation", "evidence_id": item["id"],
                                "quote": item["text"], "value": ref,
                            })
                return {"facts": facts}
            return {"facts": []}
        if code == "002":
            reports = []
            evidence = {row["id"]: row["summary"] for row in supplied["evidence"]}
            for finding in supplied["findings"]:
                source = finding["evidence_ids"][0]
                match, = [fact for fact in supplied["facts"] if fact["value"] in evidence[source]]
                reports.append({
                    "finding_id": finding["id"], "disposition": "explained",
                    "reason": f"报销凭证参考号 {match['value']} 对应流水",
                    "evidence_ids": [source, match["evidence_id"]],
                })
            assert len(reports) == 3
            return {"verdict": verdict, "items": reports}
        return {
            "verdict": verdict,
            "items": [
                {
                    "finding_id": finding["id"], "disposition": "unexplained",
                    "reason": "核对流水后仍需查证用途",
                    "evidence_ids": finding["evidence_ids"][:1],
                }
                for finding in supplied["findings"]
            ],
        }

    monkeypatch.setattr("app.main.create_llm_service", lambda _: fake_model_factory(handler))
    with TestClient(create_app(aml_settings())) as client:
        sid = create_session(client)
        files = [upload(client, sid, part.name, part.read_bytes()) for part in (xlsx, form)]
        if form.suffix == ".pdf":
            assert files[1]["pdf"]["ocr_pages"] == [1, 2]
        command = f"发起反洗钱审核\n材料类别：合成\n客户名称：{customer}"
        run = await_result(client, sid, submit(
            client, sid, command, "sample",
            [part["file_id"] for part in files],
        ))
        assert run["status"] == "succeeded", run
        report = run["message"]["content"]
        assert "尽调表的客户姓名无法与流水户名交叉核对" not in report, report
        for value in (f"笔数 {count}", incoming, outgoing, closing, "交易流水!"):
            assert value in report, report
        if code == "001":
            for value in ("顾临溪", "资金来源", "资金去向", "同日多方入账后向第三方转出",
                          "云笺会务用品商行", "55,000.00"):
                assert value in report, report
        if form.suffix == ".pdf":
            assert "PDF 第 1 页（OCR）" in report and "PDF 第 2 页（OCR）" in report
        if code == "002":
            for ref in ("R-040", "R-051", "R-062"):
                assert f"报销凭证参考号 {ref}" in report
            assert "预览表格" in report
        if code == "003":
            assert "尽调材料的主账户与流水无法交叉核对" in report
            original = Document()
            original.add_paragraph("客户姓名 陆时予（模拟）")
            original.add_paragraph(f"开户账号 {account}")
            buffer = BytesIO()
            original.save(buffer)
            supplement = upload(client, sid, "已核对的开户资料.docx", buffer.getvalue())
            command = f"补充反洗钱审核\n尽调文件ID：{files[1]['file_id']}"
            result = await_result(client, sid, submit(
                client, sid, command, "supplement",
                [part["file_id"] for part in files] + [supplement["file_id"]],
            ))
            assert result["status"] == "succeeded", result
            report = result["message"]["content"]
            assert "PDF 第 1 页（OCR）" in report
        assert LABELS[verdict] in report, report
