"""本机读取授信材料，保留 Word 段落、表行、工作表单元格、PDF 页或图像行定位。"""

import base64
import json
import math
import os
import re
import subprocess
import sys
from contextlib import closing, redirect_stdout
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.text.paragraph import Paragraph
from openpyxl.utils.cell import column_index_from_string
from PIL import Image, ImageOps

from app.nodes.document.parse import DocumentParseError, validate_office_archive
from app.nodes.document.pdf import MAX_PAGE_PIXELS, MAX_PDF_PAGES, _ocr_engine, parse_pdf
from app.nodes.document.xlsx import parse_xlsx
from app.schemas.due_diligence import IMAGE_FORMATS, MATERIAL_FORMAT_HINT, MATERIAL_SUFFIXES

LIMIT = 32 * 1024 * 1024
MAX_CHARS = 500_000
MAX_SOURCE_IMAGE_PIXELS = 40_000_000
OCR_THREADS = min(2, os.cpu_count() or 1)
PARTS = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml"}


def validate_material_signature(path: Path, suffix: str) -> None:
    suffix = suffix.lower().lstrip(".")
    if suffix not in MATERIAL_SUFFIXES:
        raise DocumentParseError("UNSUPPORTED_DOCUMENT_TYPE", MATERIAL_FORMAT_HINT)
    if path.stat().st_size > LIMIT:
        raise DocumentParseError("UPLOAD_TOO_LARGE", "单个尽调原件超过 32 MiB")
    try:
        with path.open("rb") as file:
            signature = file.read(512)
        if suffix in PARTS and signature.startswith(b"PK\x03\x04"):
            content = path.read_bytes()
            validate_office_archive(content, required=PARTS[suffix])
            with ZipFile(BytesIO(content)) as office:
                if "[Content_Types].xml" in office.namelist():
                    return
        if suffix == "pdf" and signature.startswith(b"%PDF-"):
            return
        if suffix in IMAGE_FORMATS:
            with Image.open(path, formats=[IMAGE_FORMATS[suffix]]) as image:
                if image.width * image.height > MAX_SOURCE_IMAGE_PIXELS:
                    raise DocumentParseError("UPLOAD_TOO_LARGE", "图片超过 4000 万像素")
                image.verify()
                return
    except DocumentParseError:
        raise
    except (
        SyntaxError,
        BadZipFile,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ):
        pass
    raise DocumentParseError("UNSUPPORTED_DOCUMENT_TYPE", "文件内容与支持的格式不符")


def _word(content: bytes):
    paragraphs = tables = 0
    for item in Document(BytesIO(content)).iter_inner_content():
        if isinstance(item, Paragraph):
            paragraphs += 1
            yield {"locator": f"段落 {paragraphs}", "text": item.text.strip()}
        else:
            tables += 1
            for index, row in enumerate(item.rows, 1):
                yield {
                    "locator": f"表格 {tables} 第 {index} 行",
                    "text": "\t".join(cell.text.strip() for cell in row.cells),
                }


def _cells(sheet, span, coordinates, values):
    columns = [column_index_from_string(re.match("[A-Z]+", c)[0]) for c in coordinates]
    if columns[-1] - columns[0] > 512:
        raise DocumentParseError("UPLOAD_TOO_LARGE", "表格列跨度过大")
    row = [""] * (columns[-1] - columns[0] + 1)
    for column, value in zip(columns, values, strict=True):
        row[column - columns[0]] = value.replace("\t", " ").replace("\n", " ")
    return {"locator": f"{sheet}!{span}", "text": "\t".join(row)}


def _sheet(content: bytes):
    sheet = row = ""
    coordinates, values = [], []
    for line in parse_xlsx(content, max_chars=MAX_CHARS).splitlines():
        cell = re.fullmatch(r"- ([A-Z]+)([0-9]+) (.+)", line)
        if not cell or cell[2] != row:
            if values:
                span = f"{coordinates[0]}:{coordinates[-1]}" if len(values) > 1 else coordinates[0]
                yield _cells(sheet, span, coordinates, values)
                coordinates, values = [], []
        if line.startswith("## 工作表 "):
            sheet = line.removeprefix("## 工作表 ")
        elif cell:
            row = cell[2]
            coordinates.append(cell[1] + row)
            value = cell[3]
            values.append(value if value.startswith("公式 ") else str(json.loads(value)))
        else:
            raise DocumentParseError("INVALID_XLSX", "工作表定位无法核验")
    if values:
        span = f"{coordinates[0]}:{coordinates[-1]}" if len(values) > 1 else coordinates[0]
        yield _cells(sheet, span, coordinates, values)


def _pages(content: bytes):
    parsed = parse_pdf(content, max_chars=MAX_CHARS, keep_partial=True, ocr_threads=OCR_THREADS)
    headings = list(re.finditer(r"^## 第 (\d+) 页(?:（OCR）)?$", parsed.markdown, re.M))
    if [int(h[1]) for h in headings] != list(range(1, parsed.summary.page_count + 1)):
        raise DocumentParseError("INVALID_PDF", "PDF 页码无法核验")
    for index, heading in enumerate(headings):
        stop = headings[index + 1].start() if index + 1 < len(headings) else len(parsed.markdown)
        number = index + 1
        block = {
            "locator": f"第 {number} 页",
            "text": parsed.markdown[heading.end() : stop].strip(),
        }
        if number in parsed.summary.unreadable_pages:
            block["quality"] = "partial"
        elif number in parsed.summary.ocr_pages:
            block["quality"] = "ocr"
        yield block


def document_rgb(image: Image.Image) -> Image.Image:
    """Flatten transparent scans on white paper before OCR or JPEG encoding."""
    if not image.has_transparency_data:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    page = Image.new("RGB", image.size, "white")
    page.paste(rgba, mask=rgba.getchannel("A"))
    return page


def read_image(path: Path) -> list[dict]:
    validate_material_signature(path, path.suffix)
    with Image.open(path) as image:
        pixels = image.width * image.height
        if pixels > MAX_PAGE_PIXELS:
            scale = math.sqrt(MAX_PAGE_PIXELS / pixels)
            image.thumbnail((max(1, int(image.width * scale)), max(1, int(image.height * scale))))
        recognized = _ocr_engine(OCR_THREADS)(document_rgb(ImageOps.exif_transpose(image)))
    return [
        {"locator": f"图 1 OCR 行 {index}", "text": line.strip(), "quality": "ocr"}
        for index, line in enumerate(recognized.txts or (), 1)
        if line.strip()
    ]


def _image_block(image, locator):
    image.thumbnail((2100, 2100))
    data = BytesIO()
    document_rgb(image).save(data, "JPEG", quality=88)
    return {"locator": locator, "text": "", "image": base64.b64encode(data.getvalue()).decode()}


def _routed_pages(path, vision):
    """Only transient JPEG copies can leave the local parsing process."""
    if path.suffix.lower().lstrip(".") in IMAGE_FORMATS:
        if vision:
            with Image.open(path) as image:
                return [_image_block(ImageOps.exif_transpose(image), "图 1")]
        return read_image(path)
    import pypdfium2 as pdfium

    blocks, budget = [], 12 * 1024 * 1024
    with pdfium.PdfDocument(str(path)) as doc:
        if len(doc) > MAX_PDF_PAGES:
            raise ValueError
        for n in range(len(doc)):
            with closing(doc[n]) as page:
                locator = f"第 {n + 1} 页"
                with closing(page.get_textpage()) as textpage:
                    text = textpage.get_text_bounded().strip()
                width, height = page.get_size()
                if not all(math.isfinite(v) and v > 0 for v in (width, height)):
                    raise ValueError
                scan = not text or (
                    len(text) < 160
                    and any(
                        (right - left) * (top - bottom) >= 0.35 * width * height
                        for left, bottom, right, top in (
                            obj.get_bounds()
                            for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE])
                        )
                    )
                )
                complex_table = bool(
                    re.search(
                        "资产负债表|利润表|现金流量表|损益表|银行流水|发票明细|营业执照", text
                    )
                )
                if not scan and not complex_table:
                    blocks.append({"locator": locator, "text": text})
                    continue
                with closing(page.render(scale=min(3, 2100 / max(width, height)))) as bitmap:
                    image = bitmap.to_pil().convert("RGB")
                    if scan and not complex_table and len(doc) > 4:
                        lines = _ocr_engine(OCR_THREADS)(image).txts or ()
                        value = "\n".join(lines).strip()
                        blocks.append(
                            {
                                "locator": locator,
                                "text": value or "本页无法读取",
                                "quality": "ocr" if value else "partial",
                            }
                        )
                    else:
                        block = _image_block(image, locator)
                        budget -= len(block["image"])
                        if budget < 0:
                            block = {
                                "locator": locator,
                                "text": text or "图像超过识别预算",
                                "quality": "partial",
                            }
                        blocks.append(block)
    return blocks


def _scan(path: Path, vision: bool):
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        proc = subprocess.run(
            [sys.executable, "-m", __name__, str(path.resolve()), str(int(vision))],
            capture_output=True,
            timeout=90,
            check=False,
            **options,
        )
        if proc.returncode:
            raise DocumentParseError("DOCUMENT_PARSER_UNAVAILABLE", "本地图像识别失败")
        return json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        raise DocumentParseError("DOCUMENT_PARSE_TIMEOUT", "本地图像识别超时") from None


def parse_material(path: Path, *, suffix: str, vision: bool = False) -> list[dict]:
    suffix = suffix.lower().lstrip(".")
    validate_material_signature(path, suffix)
    try:
        if suffix in IMAGE_FORMATS or (suffix == "pdf" and vision):
            source = _scan(path, vision)
        else:
            source = {"docx": _word, "xlsx": _sheet, "pdf": _pages}[suffix](path.read_bytes())
        blocks, count = [], 0
        for block in source:
            if block["text"].strip() or block.get("image"):
                count += len(block["text"])
                if count > MAX_CHARS:
                    raise DocumentParseError("REVIEW_CONTENT_TOO_LONG", "材料正文超过限制")
                blocks.append(block)
        if not blocks:
            raise DocumentParseError("DOCUMENT_NO_TEXT", "未识别到可核验文字，请人工核对原件")
        return blocks
    except DocumentParseError:
        raise
    except Exception:
        raise DocumentParseError(
            "DOCUMENT_PARSE_FAILED", "原件无法解析，请核对文件后重试"
        ) from None


if __name__ == "__main__":
    try:
        with redirect_stdout(sys.stderr):
            output = _routed_pages(Path(sys.argv[1]), sys.argv[2] == "1")
        sys.stdout.buffer.write(json.dumps(output).encode())
    except Exception:
        sys.exit(1)
