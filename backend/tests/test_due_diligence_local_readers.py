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
    validate_material_signature(path, ".png")
    with pytest.raises(DocumentParseError):
        validate_material_signature(path, ".jpg")
    with pytest.raises(DocumentParseError):
        validate_material_signature(path, ".jpeg")
    Image.new("RGB", (4, 4)).save(path, "JPEG")
    validate_material_signature(path, ".jpg")
    validate_material_signature(path, ".JPEG")
    with pytest.raises(DocumentParseError):
        validate_material_signature(path, ".png")
    path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(504))
    with pytest.raises(DocumentParseError):
        validate_material_signature(path, ".xls")


@pytest.mark.parametrize("suffix", ["doc", "xls"])
def test_legacy_suffix_is_rejected_before_reading_an_original(tmp_path, suffix):
    from app.infrastructure.documents.due_diligence_materials import parse_material

    with pytest.raises(DocumentParseError) as caught:
        parse_material(tmp_path / f"not-opened.{suffix}", suffix=suffix)
    assert caught.value.code == "UNSUPPORTED_DOCUMENT_TYPE"


@pytest.mark.parametrize("suffix", ["jpg", "jpeg", "png"])
def test_image_ocr_preserves_line_positions(tmp_path, monkeypatch, suffix):
    from types import SimpleNamespace

    from app.infrastructure.documents import due_diligence_materials as readers

    image = tmp_path / f"image.{suffix}"
    Image.new("RGB", (20, 20)).save(image)
    monkeypatch.setattr(
        readers,
        "_ocr_engine",
        lambda _: lambda im: SimpleNamespace(txts=("企业名称", "", "合成有限公司")),
    )
    assert readers.read_image(image) == [
        {"locator": "图 1 OCR 行 1", "text": "企业名称", "quality": "ocr"},
        {"locator": "图 1 OCR 行 3", "text": "合成有限公司", "quality": "ocr"},
    ]


def test_transparent_png_uses_white_paper_without_altering_original(tmp_path):
    from app.infrastructure.documents.due_diligence_materials import document_rgb

    path = tmp_path / "scan.png"
    image = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
    image.putpixel((1, 1), (0, 0, 0, 255))
    image.save(path)
    with Image.open(path) as source:
        page = document_rgb(source)
        assert page.getpixel((0, 0)) == (255, 255, 255)
        assert page.getpixel((1, 1)) == (0, 0, 0)
        assert source.getpixel((0, 0)) == (0, 0, 0, 0)


def test_phone_photo_is_accepted_and_only_ocr_copy_is_resized(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.infrastructure.documents import due_diligence_materials as readers

    photo = tmp_path / "phone.jpg"
    Image.new("RGB", (4000, 3000)).save(photo)
    original = photo.read_bytes()

    def recognize(input_image):
        assert input_image.width * input_image.height <= readers.MAX_PAGE_PIXELS
        assert abs(input_image.width / input_image.height - 4 / 3) < 0.005
        return SimpleNamespace(txts=("合成手机照片",))

    readers.validate_material_signature(photo, "jpg")
    def engine(threads):
        assert threads == readers.OCR_THREADS
        return recognize

    monkeypatch.setattr(readers, "_ocr_engine", engine)
    assert readers.read_image(photo)[0]["text"] == "合成手机照片"
    assert photo.read_bytes() == original


def test_due_diligence_pdf_retains_read_pages_when_ocr_budget_runs_out(monkeypatch):
    from io import BytesIO

    from app.nodes.document import pdf

    source = BytesIO()
    images = [Image.new("RGB", (32, 32)) for _ in range(3)]
    images[0].save(source, "PDF", save_all=True, append_images=images[1:])
    clock = iter([0, 75, 76])
    monkeypatch.setattr(pdf, "monotonic", lambda: next(clock))
    monkeypatch.setattr(pdf, "_read_page", lambda *_: ("合成材料第一页面", True, False))

    result = pdf.read_pages(source.getvalue(), max_chars=1000, deadline=74)

    assert "合成材料第一页面" in result.markdown
    assert result.summary.ocr_pages == [1]
    assert result.summary.unreadable_pages == [2, 3]


@pytest.mark.parametrize(("suffixes", "first_batch"), [
    (["docx"] * 5, [0, 1, 2, 3]),
    (["jpg", "pdf", "jpg", "docx", "xlsx"], [0, 1, 3, 4]),
    (["jpeg", "png", "jpg", "docx", "xlsx"], [0, 1, 3, 4]),
])
def test_cancelled_material_holds_cpu_slot_until_the_parser_exits(
    tmp_path, monkeypatch, suffixes, first_batch,
):
    import asyncio
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services.client.due_diligence_material_service import DueDiligenceMaterialService

    async def verify():
        ready, release, fifth_started = (asyncio.Event() for _ in range(3))
        started = []

        async def parse_in_thread(_function, path, **kwargs):
            started.append(path.parent.name)
            if len(started) == 4:
                ready.set()
            if len(started) == 5:
                fifth_started.set()
            await release.wait()
            return []

        monkeypatch.setattr(asyncio, "to_thread", parse_in_thread)
        files = SimpleNamespace(diligence_directory=lambda case, material: tmp_path / str(material))
        service = DueDiligenceMaterialService(None, files)
        case = uuid4()
        materials = [{"id": str(uuid4()), "suffix": suffix} for suffix in suffixes]
        for material in materials:
            target = tmp_path / material["id"]
            target.mkdir()
            (target / f"source.{material['suffix']}").touch()
        tasks = [asyncio.create_task(service.parse(case, material)) for material in materials]
        try:
            await asyncio.wait_for(ready.wait(), 2)
            tasks[0].cancel()
            with pytest.raises(asyncio.CancelledError):
                await tasks[0]
            await asyncio.sleep(0)
            assert not fifth_started.is_set()
            assert started == [materials[index]["id"] for index in first_batch]
        finally:
            release.set()
            await asyncio.gather(*tasks, return_exceptions=True)
        assert fifth_started.is_set()

    asyncio.run(verify(), loop_factory=asyncio.SelectorEventLoop)
