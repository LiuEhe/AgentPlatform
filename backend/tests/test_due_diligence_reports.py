"""Synthetic bank form plus optional integration with locally installed pinned templates."""

import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from docx.oxml.ns import qn

from app.infrastructure.documents import due_diligence_report as reports


def snapshot(code="template2"):
    return {
        "template_code": code,
        "company_name": "合成测试有限公司",
        "amount_wan": "48.20",
        "loan_type": "流动资金贷款",
        "kind": "draft",
        "version": 2,
        "revision": 4,
        "fields": {
            "统一社会信用代码": {"value": "TEST-001", "source": "人工核验", "evidence_ids": ["E7"]}
        },
        "evidence": [
            {
                "evidence_id": "E7",
                "material_id": "M1",
                "file_name": "合成材料.pdf",
                "locator": "第 3 页",
                "text": "合成证据原文",
            }
        ],
        "issues": [{"message": "待补经营证明"}],
        "materials": [{"material_id": "M1"}],
    }


def install_fixture(root, monkeypatch, defect=None):
    doc = Document()
    title = doc.add_paragraph()
    title.add_run("普惠小微").bold = True
    title.add_run("流动资金类贷款调查报告")
    para = doc.add_paragraph()
    para.add_run("单位 {{Te").bold = True
    para.add_run("xt1}} 尾注").italic = True
    doc.add_table(1, 1).cell(0, 0).text = "{{Text2}}"
    doc.sections[0].footer.paragraphs[0].text = "页脚 {{Text3}}"
    if defect == "extra":
        doc.add_paragraph("{{unknown}}")
    (root / "templates").mkdir()
    docfile = root / "templates/template2.docx"
    doc.save(docfile)
    mapping = {"申请人名称": "Text1", "统一社会信用代码": "Text2", "申请产品": "Text3"}
    mapfile = root / "template2.json"
    mapfile.write_text(json.dumps(mapping), encoding="utf8")
    positions = {}
    for part in (doc.part, doc.sections[0].footer.part):
        for p in part.element.xpath(".//w:p"):
            text = "".join(node.text or "" for node in p.xpath(".//w:t"))
            for field, token in mapping.items():
                if "{{" + token + "}}" in text:
                    positions[field] = [
                        {"part": str(part.partname)[1:], "xpath": p.getroottree().getpath(p)}
                    ]
    if defect == "position":
        positions["申请人名称"][0]["xpath"] += "[2]"
    if defect == "missing":
        mapping["缺项"] = "Text9"
        mapfile.write_text(json.dumps(mapping), encoding="utf8")
        positions["缺项"] = []
    contract = {
        "version": "fixture",
        "templates": {
            "template2": {
                "template_sha256": sha256(docfile.read_bytes()).hexdigest(),
                "mapping_sha256": sha256(mapfile.read_bytes()).hexdigest(),
                "positions": positions,
            }
        },
    }
    contractfile = root / "template_contract.json"
    contractfile.write_text(json.dumps(contract), encoding="utf8")
    monkeypatch.setattr(reports, "CONTRACT_SHA256", sha256(contractfile.read_bytes()).hexdigest())
    return docfile


def test_cross_run_bank_form_provenance_links_and_frozen_json(tmp_path, monkeypatch):
    install_fixture(tmp_path, monkeypatch)
    data = snapshot()
    original = json.dumps(data)
    output = reports.render_documents(data, tmp_path)
    assert json.dumps(data) == original
    business = Document(BytesIO(output.business))
    assert business.paragraphs[1].text == "单位 合成测试有限公司 尾注"
    assert business.paragraphs[1].runs[0].bold and business.paragraphs[1].runs[1].italic
    assert business.tables[0].cell(0, 0).text == "TEST-001"
    assert business.sections[0].footer.paragraphs[0].text == "页脚 流动资金贷款"
    assert business.paragraphs[0].text == "流动资金贷款调查报告（草稿）"
    assert "草稿" in business.paragraphs[0].text
    provenance = Document(BytesIO(output.provenance))
    assert "草稿" in provenance.paragraphs[0].text
    anchors = {node.get(qn("w:anchor")) for node in provenance.element.xpath(".//w:hyperlink")}
    bookmarks = {node.get(qn("w:name")) for node in provenance.element.xpath(".//w:bookmarkStart")}
    assert anchors and anchors <= bookmarks
    paragraphs = "\n".join(p.text for p in provenance.paragraphs)
    for expected in ("E7", "第 3 页", "合成材料.pdf", "人工核验", "待补经营证明"):
        assert expected in paragraphs
    manifest = json.loads(output.evidence)
    assert manifest["fields"] == data["fields"] and manifest["evidence"] == data["evidence"]
    assert manifest["template_sha256"] == output.template_sha256


@pytest.mark.parametrize("defect", ["position", "extra", "missing", "hash"])
def test_rejects_moved_unknown_missing_or_tampered_form(tmp_path, monkeypatch, defect):
    docfile = install_fixture(tmp_path, monkeypatch, defect)
    if defect == "hash":
        docfile.write_bytes(docfile.read_bytes() + b"x")
    with pytest.raises(reports.TemplateError):
        reports.render_documents(snapshot(), tmp_path)


def test_unresolvable_evidence_rejected(tmp_path, monkeypatch):
    install_fixture(tmp_path, monkeypatch)
    data = snapshot()
    data["evidence"] = []
    with pytest.raises(ValueError):
        reports.render_documents(data, tmp_path)


def test_confirmed_fields_without_a_dedicated_slot_are_visible(tmp_path, monkeypatch):
    install_fixture(tmp_path, monkeypatch)
    data = snapshot()
    data["fields"]["营业收入"] = {"value": "45万元", "source": "manual", "evidence_ids": ["E7"]}
    output = reports.render_documents(data, tmp_path)
    for variant in (output.business, output.provenance):
        doc = Document(BytesIO(variant))
        assert any("营业收入" in p.text and "45万元" in p.text for p in doc.paragraphs)


@pytest.mark.parametrize("code", ["template2", "puhui", "template3"])
def test_real_bank_templates_match_all_contract_positions(code):
    root = Path(__file__).resolve().parents[1] / "data/due-diligence/templates"
    if not root.exists():
        pytest.skip("需配置固定版本的银行模板资产")
    data = snapshot(code)
    data["kind"] = "formal"
    output = reports.render_documents(data, root)
    source = Document(root / f"templates/{code}.docx")
    doc = Document(BytesIO(output.business))
    assert "普惠" not in "\n".join(p.text for p in doc.paragraphs)
    assert len(doc.tables) == len(source.tables)
    assert "草稿" not in doc.paragraphs[3].text
    assert any("合成测试有限公司" in p.text for p in doc.paragraphs)
    assert "{{" not in "".join(doc.element.itertext())
    if code == "template3":
        for variant in (output.business, output.provenance):
            text = "".join(Document(BytesIO(variant)).element.itertext())
            for example in ("2300万元", "60%", "2020、12-2021、6", "XX"):
                assert example not in text
