"""从 Pandoc 分页结构提取演示文稿文字及普通表格。"""

import asyncio
import json
import re
from zipfile import BadZipFile

from app.core.errors import AppError
from app.infrastructure.pandoc import PandocRunner
from app.nodes.document.parse import DocumentParseError, bounded_markdown, validate_office_archive


async def parse_pptx(content: bytes, *, max_chars: int, pandoc: PandocRunner) -> str:
    try:
        validate_office_archive(content, required="ppt/presentation.xml")
        deadline = asyncio.get_running_loop().time() + 30
        result = await pandoc.run(
            content, source_format="pptx", target_format="json", deadline=deadline,
        )
        document = json.loads(result)
        for block in document["blocks"]:
            if block["t"] != "Header":
                continue
            _, attributes, title = block["c"]
            match = re.fullmatch(r"slide-(\d+)", attributes[0])
            if match:
                title[:0] = [{"t": "Str", "c": f"第 {match[1]} 页"}, {"t": "Space"}]
        markdown = await pandoc.run(
            json.dumps(document, ensure_ascii=False).encode("utf-8"),
            source_format="json", target_format="gfm", deadline=deadline,
        )
    except AppError as exc:
        errors = {
            "DOCUMENT_EXPORT_UNAVAILABLE": ("DOCUMENT_PARSER_UNAVAILABLE", "演示文稿解析暂不可用"),
            "DOCUMENT_EXPORT_TIMEOUT": ("DOCUMENT_PARSE_TIMEOUT", "演示文稿解析超时"),
            "EXPORT_OUTPUT_TOO_LARGE": ("REVIEW_CONTENT_TOO_LONG", "演示文稿正文超过限制"),
        }
        code, message = errors.get(exc.code, ("INVALID_PPTX", "演示文稿无法读取"))
        raise DocumentParseError(code, message) from exc
    except DocumentParseError:
        raise
    except (BadZipFile, ValueError, KeyError, TypeError) as exc:
        raise DocumentParseError("INVALID_PPTX", "演示文稿无法读取") from exc
    text = markdown.decode("utf-8").strip()
    if not text:
        raise DocumentParseError("INVALID_PPTX", "演示文稿没有可读取的文字")
    return bounded_markdown(text, max_chars)
