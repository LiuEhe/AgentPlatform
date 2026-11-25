"""保留工作表与单元格来源，按工作表顺序读取 XLSX。"""

import json
from io import BytesIO

from openpyxl import load_workbook

from app.nodes.document.parse import DocumentParseError, bounded_markdown, validate_office_archive

MAX_ROWS = 10_000
MAX_COLUMNS = 256
MAX_CELLS_SCANNED = 500_000


def parse_xlsx(content: bytes, *, max_chars: int) -> str:
    lines: list[str] = []
    chars = 0
    seen = 0
    found = False
    workbook = cached = None

    def append(line: str) -> None:
        nonlocal chars
        chars += len(line) + 1
        if chars > max_chars + 1:
            raise DocumentParseError("REVIEW_CONTENT_TOO_LONG", "工作簿正文超过限制")
        lines.append(line)

    try:
        validate_office_archive(content, required="xl/workbook.xml")
        workbook = load_workbook(BytesIO(content), read_only=True, keep_links=False)
        cached = load_workbook(BytesIO(content), read_only=True, data_only=True, keep_links=False)
        for sheet in workbook.worksheets:
            if (
                sheet.max_row is not None and sheet.max_row > MAX_ROWS
                or sheet.max_column is not None and sheet.max_column > MAX_COLUMNS
            ):
                raise DocumentParseError("UPLOAD_TOO_LARGE", "工作表行列数超过限制")
            values = cached[sheet.title]
            # 以实际 XML 行列为准，防止来源文件声明的尺寸遮住已有数据。
            sheet.reset_dimensions()
            values.reset_dimensions()
            append(f"## 工作表 {sheet.title}")
            for index, (raw_row, cached_row) in enumerate(
                zip(sheet.iter_rows(), values.iter_rows(), strict=True), 1,
            ):
                seen += len(raw_row)
                if index > MAX_ROWS or len(raw_row) > MAX_COLUMNS or seen > MAX_CELLS_SCANNED:
                    raise DocumentParseError("UPLOAD_TOO_LARGE", "工作簿扫描范围超过限制")
                for cell, cached_cell in zip(raw_row, cached_row, strict=True):
                    if cell.value is None:
                        continue
                    found = True
                    if cell.data_type == "f":
                        formula = cell.value if isinstance(cell.value, str) else cell.value.text
                        value = (
                            json.dumps(cached_cell.value, ensure_ascii=False, default=str)
                            if cached_cell.value is not None else "缺少缓存，待核验"
                        )
                        append(f"- {cell.coordinate} 公式 {formula}，缓存 {value}")
                    else:
                        value = json.dumps(cell.value, ensure_ascii=False, default=str)
                        append(f"- {cell.coordinate} {value}")
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError("INVALID_XLSX", "工作簿无法读取") from exc
    finally:
        if workbook is not None:
            workbook.close()
        if cached is not None:
            cached.close()
    if not found:
        raise DocumentParseError("INVALID_XLSX", "工作簿没有可读取的单元格")
    return bounded_markdown("\n".join(lines), max_chars)
