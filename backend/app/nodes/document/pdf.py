"""在有时限的独立进程中逐页读取 PDF，并对扫描页执行 OCR。"""

import json
import logging
import math
import os
import subprocess
import sys
from contextlib import closing, redirect_stdout
from functools import cache
from pathlib import Path

from app.nodes.document.parse import DocumentParseError, bounded_markdown
from app.schemas.document import ParsedPdf, PdfParseSummary

logger = logging.getLogger(__name__)
PDF_TIMEOUT_SECONDS = 90
MAX_PDF_PAGES = 100
MAX_PAGE_PIXELS = 8_000_000


def parse_pdf(content: bytes, *, max_chars: int) -> ParsedPdf:
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        result = subprocess.run(
            [sys.executable, "-m", "app.nodes.document.pdf", str(max_chars)],
            input=content, capture_output=True, timeout=PDF_TIMEOUT_SECONDS, check=False, **options,
        )
    except subprocess.TimeoutExpired as exc:
        raise DocumentParseError(
            "DOCUMENT_PARSE_TIMEOUT", "PDF 解析超时，请缩小文档后重试",
        ) from exc
    except OSError as exc:
        raise DocumentParseError("DOCUMENT_PARSER_UNAVAILABLE", "PDF 解析程序不可用") from exc
    try:
        if result.returncode == 0:
            return ParsedPdf.model_validate_json(result.stdout)
        code, message = json.loads(result.stdout)
        if not isinstance(code, str) or not isinstance(message, str):
            raise ValueError
    except (ValueError, TypeError) as exc:
        raise DocumentParseError("DOCUMENT_PARSER_UNAVAILABLE", "PDF 解析程序未正常完成") from exc
    raise DocumentParseError(code, message)


@cache
def _ocr_engine():
    try:
        import rapidocr

        model_names = {
            "Det": "PP-OCRv6_det_small.onnx",
            "Cls": "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
            "Rec": "PP-OCRv6_rec_small.onnx",
        }
        model_dir = Path(rapidocr.__file__).parent / "models"
        params = {
            f"{stage}.model_path": str(model_dir / filename)
            for stage, filename in model_names.items()
        }
        if not all(Path(path).is_file() for path in params.values()):
            raise FileNotFoundError
        return rapidocr.RapidOCR(params=params)
    except Exception as exc:
        logger.warning("PDF 文字识别初始化失败 | 异常类型=%s",
                       type(exc).__name__)
        raise DocumentParseError("DOCUMENT_PARSER_UNAVAILABLE", "本地 PDF OCR 不可用") from exc


def _read_page(page, image_type) -> tuple[str, bool, bool]:
    width, height = page.get_size()
    if not all(math.isfinite(value) and value > 0 for value in (width, height)):
        return "", False, True
    with closing(page.get_textpage()) as text_page:
        text = text_page.get_text_bounded().strip()
    visible_chars = sum(char.isalnum() for char in text)
    has_large_image = False
    if visible_chars < 160:
        for image in page.get_objects(filter=[image_type]):
            left, bottom, right, top = image.get_bounds()
            if (right - left) * (top - bottom) >= width * height * 0.35:
                has_large_image = True
                break
    if text and not has_large_image:
        return text, False, False
    scale = min(3.0, math.sqrt(MAX_PAGE_PIXELS / width / height), 8192 / max(width, height))
    try:
        engine = _ocr_engine()
        with closing(page.render(scale=scale)) as bitmap:
            recognized = engine(bitmap.to_pil().convert("RGB"))
        lines = recognized.txts or ()
        ocr = "\n".join(line.strip() for line in lines if line.strip())
    except DocumentParseError:
        raise
    except Exception as exc:
        logger.warning("PDF 页面文字识别失败 | 异常类型=%s", type(exc).__name__)
        return text, False, True
    if not ocr or (text and sum(char.isalnum() for char in ocr) <= visible_chars):
        return text, False, True
    return ocr, True, False


def read_pages(content: bytes, *, max_chars: int) -> ParsedPdf:
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(content)
    except pdfium.PdfiumError as exc:
        raise DocumentParseError("INVALID_PDF", "PDF 已损坏、加密或无法读取") from exc
    with document:
        page_count = len(document)
        if page_count > MAX_PDF_PAGES:
            raise DocumentParseError("UPLOAD_TOO_LARGE", f"PDF 最多支持 {MAX_PDF_PAGES} 页")
        ocr_pages, unreadable_pages, blocks = [], [], []
        chars = 0
        found = False
        for index in range(page_count):
            number = index + 1
            try:
                with closing(document[index]) as page:
                    text, used_ocr, unreadable = _read_page(
                        page, pdfium.raw.FPDF_PAGEOBJ_IMAGE,
                    )
            except pdfium.PdfiumError:
                text, used_ocr, unreadable = "", False, True
            if used_ocr:
                ocr_pages.append(number)
            if unreadable:
                unreadable_pages.append(number)
            if text:
                found = True
            heading = f"## 第 {number} 页" + ("（OCR）" if used_ocr else "")
            block = f"{heading}\n\n{text}"
            if unreadable:
                block += "\n\n[本页有内容未能识别，请核对原件。]"
            chars += len(block) + (2 if blocks else 0)
            if chars > max_chars:
                raise DocumentParseError("REVIEW_CONTENT_TOO_LONG", "PDF 正文超过限制")
            blocks.append(block)
    if not found:
        raise DocumentParseError("PDF_NO_TEXT", "PDF 没有可读取的文字，请检查扫描质量后重试")
    return ParsedPdf(
        markdown=bounded_markdown("\n\n".join(blocks), max_chars),
        summary=PdfParseSummary(
            page_count=page_count, ocr_pages=ocr_pages, unreadable_pages=unreadable_pages,
        ),
    )


def _main() -> int:
    try:
        with redirect_stdout(sys.stderr):
            parsed = read_pages(sys.stdin.buffer.read(), max_chars=int(sys.argv[1]))
        sys.stdout.buffer.write(parsed.model_dump_json().encode("utf-8"))
        return 0
    except DocumentParseError as error:
        sys.stdout.buffer.write(json.dumps([error.code, error.message]).encode("utf-8"))
        return 1


if __name__ == "__main__":
    raise SystemExit(_main())
