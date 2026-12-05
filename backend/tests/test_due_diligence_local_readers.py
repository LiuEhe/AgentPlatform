from zipfile import ZipFile

import pytest
from docx import Document
from openpyxl import Workbook
from PIL import Image

from app.nodes.document.parse import DocumentParseError


def test_word_and_sheet_locators_survive_blank_paragraphs_and_sparse_rows(tmp_path):
    from app.infrastructure.documents.due_diligence_materials import parse_material

    path = tmp_path / "original"
    doc = Document()
    doc.add_paragraph()
    doc.add_paragraph("企业名称：示例企业")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "营业执照"
    doc.save(path)
    blocks = parse_material(path, suffix=".docx")
    assert blocks == [
        {"locator": "段落 2", "text": "企业名称：示例企业"},
        {"locator": "表格 1 第 1 行", "text": "营业执照"},
    ]
    workbook = Workbook()
    workbook.active.title = "合成报表"
    workbook.active["C7"] = "营业收入"
    workbook.active["D7"] = 123
    workbook.save(path)
    blocks = parse_material(path, suffix="xlsx")
    assert blocks == [{"locator": "合成报表!C7:D7", "text": "营业收入\t123"}]


def test_signature_checks_office_type_and_jpeg_image(tmp_path):
    from app.infrastructure.documents.due_diligence_materials import validate_material_signature

    path = tmp_path / "file"
    with ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", "fake")
    with pytest.raises(DocumentParseError):
        validate_material_signature(path, "docx")
    Image.new("RGB", (4, 4)).save(path, "PNG")
    with pytest.raises(DocumentParseError):
        validate_material_signature(path, ".jpg")
    Image.new("RGB", (4, 4)).save(path, "JPEG")
    validate_material_signature(path, ".jpg")
    path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(504))
    with pytest.raises(DocumentParseError):
        validate_material_signature(path, ".xls")


@pytest.mark.parametrize("suffix", ["doc", "xls"])
def test_legacy_suffix_is_rejected_before_reading_an_original(tmp_path, suffix):
    from app.infrastructure.documents.due_diligence_materials import parse_material

    with pytest.raises(DocumentParseError) as caught:
        parse_material(tmp_path / f"not-opened.{suffix}", suffix=suffix)
    assert caught.value.code == "UNSUPPORTED_DOCUMENT_TYPE"


def test_jpg_ocr_preserves_line_positions(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.infrastructure.documents import due_diligence_materials as readers

    image = tmp_path / "image.jpg"
    Image.new("RGB", (20, 20)).save(image)
    monkeypatch.setattr(
        readers,
        "_ocr_engine",
        lambda: lambda im: SimpleNamespace(txts=("企业名称", "", "合成有限公司")),
    )
    assert readers.read_jpg(image) == [
        {"locator": "图 1 OCR 行 1", "text": "企业名称", "quality": "ocr"},
        {"locator": "图 1 OCR 行 3", "text": "合成有限公司", "quality": "ocr"},
    ]
