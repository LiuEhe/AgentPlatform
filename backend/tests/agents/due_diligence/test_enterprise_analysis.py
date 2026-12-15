import asyncio
import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.agents.due_diligence.calculations.financial import financial
from app.agents.due_diligence.calculations.ledger import ledger
from app.agents.due_diligence.credit import extract_evidence, field_candidates, reviewed_case_result
from app.agents.due_diligence.extraction.tables import table_evidence
from app.agents.due_diligence.graph.credit_workflow import recognize
from app.agents.due_diligence.nodes.analysis import apply_analysis_edit, report_analysis
from app.agents.due_diligence.nodes.credit_review import _has_date, risk_message
from app.agents.due_diligence.nodes.narrative import verified_text
from app.schemas.due_diligence import AnalysisEdit

COMPANY = "合成制造有限公司"
CASE = dict(company_name=COMPANY, phase="review", template_code="template2", amount_wan="100")


def doc(kind, content, mid=None):
    mid = mid or kind
    blocks = [dict(locator="第 1 页", text=content)]
    return dict(
        id=mid,
        file_name=mid + ".pdf",
        blocks=blocks,
        type_id=kind,
        status="complete",
        included=True,
        evidence=extract_evidence(mid, kind, blocks),
    )


def sheet(kind, lines, mid=None):
    item = doc(kind, "", mid)
    blocks = [{"locator": f"明细!A{i}:J{i}", "text": line} for i, line in enumerate(lines, 1)]
    item.update(blocks=blocks, evidence=table_evidence(item["id"], kind, blocks, COMPANY))
    return item


def statement(year, revenue, profit, mid):
    return doc(
        "M39",
        f"企业名称：{COMPANY}\n报表期间：{year}年\n营业收入：{revenue}万元\n净利润：{profit}万元\n资产总计：100万元\n负债合计：60万元\n所有者权益合计：40万元\n流动负债合计：0元\n流动资产合计：30万元\n应收账款：10万元",
        mid,
    )


def by_metric(analysis):
    return {(m["period"], m["label"]): m["value"] for m in analysis["metrics"]}


@pytest.mark.parametrize("index", range(1, 31))
def test_thirty_synthetic_companies_without_model(index):
    name = f"合成制造{index}有限公司"
    current = statement(2025, index * 12, 3, "a")
    prior = statement(2024, index * 10, 4, "b")
    for material in (current, prior):
        material["blocks"][0]["text"] = material["blocks"][0]["text"].replace(COMPANY, name)
        material["evidence"] = extract_evidence(material["id"], "M39", material["blocks"])
    case = {**CASE, "company_name": name}
    result = reviewed_case_result(case, [prior, current], {})
    metrics = by_metric(result["analysis"])
    assert metrics["2025", "营业收入增长率"] == "20.00"
    assert metrics["2025", "资产负债率"] == "60.00"
    assert metrics["2025", "流动比率"] is None
    assert metrics["2025", "应收账款周转天数"] == str(
        (Decimal(3650) / (12 * index)).quantize(Decimal(".01"), rounding="ROUND_HALF_UP")
    )
    assert any("增收" in q["title"] for q in result["analysis"]["questions"])
    assert all(m["evidence_ids"] for m in result["analysis"]["metrics"] if m["value"] is not None)
    assert financial([], {}, set()) == []


@pytest.mark.parametrize(
    "value,hit",
    [
        ("贷款已逾期90天", True),
        ("无当前逾期", False),
        ("不存在逾期", False),
        ("有未结清不良贷款", True),
        ("无逾期记录", False),
        ("历史逾期，已结清", True),
        ("未被列入失信", False),
        ("存在被执行", True),
        ("无逾期，但有涉诉", True),
    ],
)
def test_risk_meaning(value, hit):
    assert bool(risk_message({"value": value, "source_field": "征信结论"})) == hit


def test_credit_date_and_operating_identifiers():
    assert not _has_date(
        [{"source_field": "报告日期", "value": f"{date.today().year + 1}-01-01"}], {"报告日期"}
    )
    for amount, hit in (("0元", False), ("50,000元", True)):
        assert bool(risk_message({"source_field": "逾期金额", "value": amount})) == hit
    rows = [
        doc("M67", f"用电户名：{COMPANY}\n统计期间：2023年\n用电户号：12345"),
        doc("M69", f"经营主体：{COMPANY}\n统计期间：2025年\n发票号码：23456"),
    ]
    result = reviewed_case_result(CASE, rows, {})
    assert "MISSING_FINANCIAL" in {i["code"] for i in result["issues"]}


def test_reconciliation_reclassify_and_revoke():
    bank = sheet(
        "M11",
        [
            "交易日期\t户名\t账号\t对方户名\t收入金额\t支出金额\t余额\t摘要\t流水号",
            f"2025-01-02\t{COMPANY}\tA\t甲公司\t100\t\t200\t货款\t1",
            f"2025-01-02\t{COMPANY}\tA\t乙公司\t15\t\t215\t往来\t2",
            f"2025-01-03\t{COMPANY}\tA\t银行\t50\t\t265\t贷款入账\t3",
        ],
    )
    invoice = sheet(
        "M69",
        [
            "发票号码\t开票日期\t销方名称\t购方名称\t不含税金额\t税额\t发票状态",
            f"01\t2025-01-01\t{COMPANY}\t甲公司\t200\t26\t正常",
            f"01\t2025-01-01\t{COMPANY}\t甲公司\t200\t26\t正常",
            f"02\t2025-01-02\t{COMPANY}\t甲公司\t30\t3.9\t红字",
            f"03\t2025-01-03\t{COMPANY}\t甲公司\t20\t2.6\t作废",
        ],
    )
    docs = [bank, invoice, statement(2025, 1, 1, "m")]
    result = reviewed_case_result(CASE, docs, {})
    m = by_metric(result["analysis"])
    assert m["2025", "经营回款金额"] == "100.00"
    assert m["2025", "销项开票不含税金额"] == "170.00"
    assert m["2025", "营业收入与销项开票不含税金额差额"] == "9830.00"
    assert result["analysis"]["monthly"][0]["income"] == "165.00"

    def change(kind, key, text="", confirmed=False):
        return apply_analysis_edit(
            CASE,
            result,
            docs,
            AnalysisEdit(kind=kind, key=key, text=text, confirmed=confirmed, revision=1),
        )

    result = change("chapter", "营业额交叉检验", "经核实", True)
    assert "营业额交叉检验" in report_analysis(result, "formal")
    result = change("transaction", bank["evidence"][1]["id"], "经营回款")
    assert by_metric(result["analysis"])["2025", "经营回款金额"] == "115.00"
    assert "营业额交叉检验" not in report_analysis(result, "formal")


def test_incomplete_table_and_transfer_pair():
    header = "交易日期\t户名\t账号\t对方账号\t收入金额\t支出金额"
    left = f"2025-01-02\t{COMPANY}\tA\tB\t100\t"
    right = f"2025-01-02\t{COMPANY}\tB\tA\t\t100"
    for lines in ([header, left, right], [header, left, "2025-02-01\t缺失"]):
        evidence = sheet("M11", lines)["evidence"]
        rows, metrics, _, _, _ = ledger([{**e, "file_name": "x"} for e in evidence], {})
        assert not metrics
        assert all(r.get("excluded") or r.get("linked_id") for r in rows["transactions"])


def test_risk_disclosed_in_formal_bank_report():
    from io import BytesIO
    from pathlib import Path

    from docx import Document

    from app.infrastructure.documents.due_diligence_report import render_documents

    rows = [
        doc("M03", f"名称：{COMPANY}\n统一社会信用代码：91310000MA1234567A"),
        doc("M04", f"公司名称：{COMPANY}\n股东名称：张合成\n实际控制人：张合成"),
        doc("M05", "姓名：张合成\n公民身份号码：110101199001010017"),
        doc(
            "M31",
            f"客户名称：{COMPANY}\n申请金额：100万元\n期限：12个月\n用途：采购原材料\n利率：3.20%",
        ),
        doc("M49", f"查询主体：{COMPANY}\n查询日期：2025-01-01\n查询范围：全国\n查询结果：无涉诉"),
        doc("M21", f"主体名称：{COMPANY}\n报告日期：2025-01-01\n征信结论：贷款已逾期90天"),
        statement(2025, 200, 30, "z"),
    ]
    fields = field_candidates(
        [e for row in rows for e in row["evidence"]], template_code="template2"
    )
    saved = {f["field_key"]: {**f, "confirmed": True} for f in fields}
    result = reviewed_case_result(CASE, rows, {"fields": saved})
    assert result["formal_ready"] and not any(i["blocking"] for i in result["issues"])
    saved.update(report_analysis(result, "formal"))
    assert "尚待调查人核实" in saved["风险分析"]["value"]
    root = Path(__file__).resolve().parents[3] / "data/due-diligence/bank-forms"
    if root.exists():
        out = render_documents(
            {**CASE, **result, "kind": "formal", "version": 1, "revision": 1, "fields": saved}, root
        )
        for binary in (out.business, out.provenance):
            assert "尚待调查人核实" in "".join(Document(BytesIO(binary)).element.itertext())


def test_narrative_cannot_introduce_new_amounts():
    key = "m123456789abc"
    allowed = {key: dict(period="2025", label="营业收入", value="20.00", unit="元")}
    assert "20.00元" in verified_text("{{" + key + "}}待核实", allowed)
    for bad in ("多出99元", "{{m111111111111}}", "同比增长三成", "提高50%"):
        assert not verified_text("{{" + key + "}}" + bad, allowed)


def test_image_is_ephemeral_and_requires_enabled_model(monkeypatch):
    from app.agents.due_diligence.extraction import routing

    async def verify():
        async def parse(item):
            if not item["vision"]:
                return [{"locator": "图 1", "quality": "ocr", "text": "营业执照"}]
            return [{"image": "fakeimage", "locator": "图 1", "text": ""}]

        async def invoke(model, schema, prompt, payload):
            assert payload[0]["image_url"]["url"].endswith("fakeimage")
            return {
                "text": f"营业执照\n名称：{COMPANY}",
                "type_id": "M03",
                "fields": [],
                "incomplete": False,
            }

        monkeypatch.setattr(routing, "call_material_model", invoke)
        resources = SimpleNamespace(parse_diligence=parse, diligence_vision=False)
        context = SimpleNamespace(
            resources=resources,
            model=object(),
            stage=lambda _: None,
            model_slots=asyncio.Semaphore(1),
        )
        item = {
            "id": "x",
            "type_id": "M03",
            "suffix": "jpg",
            "type_manual": True,
            "file_name": "x.jpg",
        }
        state = {"input": (CASE, [item], {"x"}, None)}
        result = await recognize(state, SimpleNamespace(context=context))
        assert result["changed"][0]["blocks"][0]["quality"] == "ocr"
        resources.diligence_vision = True
        result = await recognize(state, SimpleNamespace(context=context))
        assert "fakeimage" not in json.dumps(result)
        assert result["changed"][0]["evidence"][0]["value"] == COMPANY

    asyncio.run(verify(), loop_factory=asyncio.SelectorEventLoop)


def test_vision_table_requires_human_confirmation_and_scopes_numeric_columns():
    item = doc("M39", f"企业名称：{COMPANY}\n单位：万元\n科目\t2025年\t2024年\n营业收入\t6\t5")
    item["blocks"][0]["quality"] = "vision"
    item["evidence"] = extract_evidence("M39", "M39", item["blocks"])
    result = reviewed_case_result(CASE, [item], {})
    assert by_metric(result["analysis"])["2025", "营业收入增长率"] == "20.00"
    assert any(i["code"] == "IMAGE_REVIEW_REQUIRED" for i in result["issues"])
    question = next(q for q in result["analysis"]["questions"] if q["title"] == "图像原件核验")
    edit = AnalysisEdit(
        kind="question", key=question["key"], text="已对照原件", status="已解决", revision=1
    )
    after = apply_analysis_edit(CASE, result, [item], edit)
    assert not any(i["code"] == "IMAGE_REVIEW_REQUIRED" for i in after["issues"])


def test_real_mixed_pdf_routes_only_scanned_page_as_image(tmp_path):
    from io import BytesIO

    import pypdfium2 as pdfium
    from PIL import Image
    from test_attachment_formats import _text_pdf

    from app.infrastructure.documents.due_diligence_materials import parse_material

    scan = BytesIO()
    Image.new("RGB", (200, 100), "white").save(scan, "PDF")
    path = tmp_path / "sample.pdf"
    with (
        pdfium.PdfDocument(_text_pdf()) as text,
        pdfium.PdfDocument(scan.getvalue()) as photo,
        pdfium.PdfDocument.new() as merged,
    ):
        merged.import_pages(text)
        merged.import_pages(photo)
        merged.save(str(path))
    native, image = parse_material(path, suffix="pdf", vision=True)
    assert native["text"] == "NATIVE REVENUE" and "image" not in native
    assert image["locator"] == "第 2 页" and image["image"] and not image["text"]
    native, scanned = parse_material(path, suffix="pdf")
    assert "image" not in scanned and "image" not in native


def test_scope_counters_and_refunds():
    utility = [
        doc("M67", f"用电户名：{COMPANY}\n计费期间：{year}年\n用电量：{amount}度", str(year))
        for year, amount in [(2025, 80), (2024, 100)]
    ]
    docs = [
        *utility,
        statement(2025, 100, 20, "a"),
        statement(2024, 80, 10, "b"),
        doc("M39", f"企业名称：{COMPANY}\n报表期间：2025年\n短期借款：10万元\n长期借款：5万元"),
        doc("M21", f"主体名称：{COMPANY}\n报告日期：2025-12-31\n余额：13万元\n征信结论：无逾期"),
        sheet(
            "M11",
            [
                "交易日期\t户名\t账号\t对方户名\t收入金额\t支出金额\t摘要",
                f"2025-02-03\t{COMPANY}\tA\t甲\t100\t\t货款",
                f"2025-02-04\t{COMPANY}\tA\t甲\t\t100\t退款",
            ],
        ),
    ]
    result = reviewed_case_result(CASE, docs, {})
    metrics = by_metric(result["analysis"])
    assert metrics["2025", "借款与征信余额差额"] == "20000.00"
    assert metrics["2025", "用电量增长率"] == "-20.00"
    assert ("2025", "经营回款金额") not in metrics
    assert all(r["linked_id"] for r in result["details"]["transactions"])
