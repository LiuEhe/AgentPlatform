"""本机读取授信材料，保留 Word 段落、表行、工作表单元格、PDF 页或图像行定位。"""

import json
import os
import re
import subprocess
import sys
from contextlib import redirect_stdout
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.text.paragraph import Paragraph
from PIL import Image

from app.nodes.document.parse import DocumentParseError, validate_office_archive
from app.nodes.document.pdf import MAX_PAGE_PIXELS, _ocr_engine, parse_pdf
from app.nodes.document.xlsx import parse_xlsx
from app.schemas.due_diligence import MATERIAL_SUFFIXES

LIMIT = 32 * 1024 * 1024
MAX_CHARS = 500_000
PARTS = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml"}


def validate_material_signature(path: Path, suffix: str) -> None:
    suffix = suffix.lower().lstrip(".")
    if suffix not in MATERIAL_SUFFIXES:
        raise DocumentParseError("UNSUPPORTED_DOCUMENT_TYPE", "只支持 DOCX、XLSX、PDF、JPG")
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
        if suffix == "jpg" and signature.startswith(b"\xff\xd8\xff"):
            with Image.open(path) as image:
                if image.format == "JPEG":
                    if image.width * image.height > MAX_PAGE_PIXELS:
                        raise DocumentParseError("UPLOAD_TOO_LARGE", "图片像素超过本地识别限制")
                    image.verify()
                    return
    except DocumentParseError:
        raise
    except (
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


def _sheet(content: bytes):
    sheet = row = ""
    coordinates, values = [], []
    for line in parse_xlsx(content, max_chars=MAX_CHARS).splitlines():
        cell = re.fullmatch(r"- ([A-Z]+)([0-9]+) (.+)", line)
        if not cell or cell[2] != row:
            if values:
                span = f"{coordinates[0]}:{coordinates[-1]}" if len(values) > 1 else coordinates[0]
                yield {"locator": f"{sheet}!{span}", "text": "\t".join(values)}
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
        yield {"locator": f"{sheet}!{span}", "text": "\t".join(values)}


def _pages(content: bytes):
    parsed = parse_pdf(content, max_chars=MAX_CHARS)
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


def read_jpg(path: Path) -> list[dict]:
    validate_material_signature(path, "jpg")
    with Image.open(path) as image:
        recognized = _ocr_engine()(image.convert("RGB"))
    return [
        {"locator": f"图 1 OCR 行 {index}", "text": line.strip(), "quality": "ocr"}
        for index, line in enumerate(recognized.txts or (), 1)
        if line.strip()
    ]


def _jpg(path: Path):
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        proc = subprocess.run(
            [sys.executable, "-m", __name__, str(path.resolve())],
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


def parse_material(path: Path, *, suffix: str) -> list[dict]:
    suffix = suffix.lower().lstrip(".")
    validate_material_signature(path, suffix)
    try:
        if suffix == "jpg":
            source = _jpg(path)
        else:
            source = {"docx": _word, "xlsx": _sheet, "pdf": _pages}[suffix](path.read_bytes())
        blocks, count = [], 0
        for block in source:
            if block["text"].strip():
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
            output = read_jpg(Path(sys.argv[1]))
        sys.stdout.buffer.write(json.dumps(output).encode())
    except Exception:
        sys.exit(1)
