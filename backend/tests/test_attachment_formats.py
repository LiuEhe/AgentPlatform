import asyncio
import subprocess
from io import BytesIO

import pypdfium2 as pdfium
import pytest
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings
from app.infrastructure.pandoc import PandocRunner, resolve_bundled_pandoc
from app.nodes.document.parse import DocumentParseError, attachment_format
from app.nodes.document.pdf import parse_pdf
from app.nodes.document.pptx import parse_pptx
from app.nodes.document.xlsx import parse_xlsx


def _text_pdf():
    stream = b"BT /F1 18 Tf 30 100 Td (NATIVE REVENUE) Tj ET"
    objects = (
        b"<</Type /Catalog /Pages 2 0 R>>",
        b"<</Type /Pages /Kids [3 0 R] /Count 1>>",
        b"<</Type /Page /Parent 2 0 R /MediaBox [0 0 300 150]"
        b"/Contents 4 0 R /Resources <</Font <</F1 5 0 R>>>>>>",
        f"<</Length {len(stream)}>>\nstream\n".encode() + stream + b"\nendstream",
        b"<</Type /Font /Subtype /Type1 /BaseFont /Helvetica>>",
    )
    document = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(document))
        document.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(document)
    document.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        document.extend(f"{offset:010} 00000 n \n".encode())
    document.extend(
        f"trailer\n<</Size {len(objects) + 1} /Root 1 0 R>>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(document)


def test_pdf_preserves_native_and_scanned_pages():
    image = Image.new("RGB", (900, 380), "white")
    ImageDraw.Draw(image).text(
        (64, 100), "SUPPLIER LICENSE 2026", font=ImageFont.load_default(size=52), fill="black",
    )
    scanned, merged = BytesIO(), BytesIO()
    image.save(scanned, format="PDF", resolution=144)
    with (
        pdfium.PdfDocument(_text_pdf()) as first,
        pdfium.PdfDocument(scanned.getvalue()) as second,
        pdfium.PdfDocument.new() as target,
    ):
        target.import_pages(first)
        target.import_pages(second)
        target.save(merged)

    result = parse_pdf(merged.getvalue(), max_chars=10_000)
    assert "## 第 1 页\n\nNATIVE REVENUE" in result.markdown
    assert "## 第 2 页（OCR）" in result.markdown
    assert "LICENSE 2026" in result.markdown.upper()
    assert result.summary.ocr_pages == [2]
    assert result.summary.unreadable_pages == []


def test_xlsx_preserves_sparse_coordinates_and_missing_formula_cache():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "经营数据"
    sheet["C3"] = "收入"
    sheet["D3"] = 250
    sheet["D4"] = "=SUM(D3)"
    doc = BytesIO()
    workbook.save(doc)
    result = parse_xlsx(doc.getvalue(), max_chars=1000)
    assert "工作表 经营数据" in result
    assert 'C3 "收入"' in result
    assert "D3 250" in result
    assert "D4 公式 =SUM(D3)，缓存 缺少缓存，待核验" in result
    with pytest.raises(DocumentParseError, match="超过限制"):
        parse_xlsx(doc.getvalue(), max_chars=15)
    assert attachment_format("经营数据.XLSX") == "xlsx"


def test_pptx_retains_slide_numbers():
    binary = resolve_bundled_pandoc()
    presentation = subprocess.run(
        [str(binary), "-f", "markdown", "-t", "pptx", "--sandbox", "-o", "-"],
        input=b"# Overview\n\nFirst slide text.\n\n# Results\n\nSecond slide text.\n",
        check=True, capture_output=True, timeout=20,
    ).stdout

    async def check():
        runner = PandocRunner(Settings(_env_file=None))
        await runner.initialize()
        try:
            return await parse_pptx(presentation, max_chars=1000, pandoc=runner)
        finally:
            await runner.aclose()

    result = asyncio.run(check())
    assert "第 1 页" in result and "First slide text." in result
    assert "第 2 页" in result and "Second slide text." in result
