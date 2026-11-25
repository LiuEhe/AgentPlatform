"""公共文件格式和解析边界。"""

from io import BytesIO
from pathlib import PurePath
from zipfile import BadZipFile, ZipFile

from app.nodes.document.docx_to_markdown import DocumentReadError, convert_docx_to_markdown

ATTACHMENT_FORMATS = frozenset({"docx", "pdf", "xlsx", "pptx"})


class DocumentParseError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


def attachment_format(filename: str) -> str:
    suffix = PurePath(filename.replace("\\", "/")).suffix.casefold().removeprefix(".")
    if suffix not in ATTACHMENT_FORMATS:
        raise DocumentParseError("UNSUPPORTED_DOCUMENT_TYPE", "只支持 DOCX、PDF、XLSX、PPTX")
    return suffix


def validate_office_archive(
    content: bytes, *, required: str | None = None,
    max_archive_entries: int = 2000, max_uncompressed_bytes: int = 104857600,
) -> None:
    with ZipFile(BytesIO(content)) as archive:
        entries = archive.infolist()
        if (
            len(entries) > max_archive_entries
            or sum(entry.file_size for entry in entries) > max_uncompressed_bytes
        ):
            raise DocumentParseError("UPLOAD_TOO_LARGE", "文档解压内容超过限制")
        if required and required not in archive.namelist():
            raise BadZipFile("Missing document part")


def bounded_markdown(text: str, max_chars: int) -> str:
    if len(text) > max_chars:
        raise DocumentParseError("REVIEW_CONTENT_TOO_LONG", "文档正文超过限制")
    return text


def parse_docx(
    content: bytes,
    *,
    max_chars: int,
    max_archive_entries: int = 2000,
    max_uncompressed_bytes: int = 104857600,
) -> str:
    try:
        validate_office_archive(
            content, max_archive_entries=max_archive_entries,
            max_uncompressed_bytes=max_uncompressed_bytes,
        )
        markdown = convert_docx_to_markdown(content)
    except DocumentParseError:
        raise
    except (BadZipFile, DocumentReadError, ValueError) as exc:
        raise DocumentParseError("INVALID_DOCX", "文档无法读取或不含有效文字") from exc
    return bounded_markdown(markdown, max_chars)
