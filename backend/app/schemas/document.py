"""可随原件保存并返回给调用方的文档解析结果。"""

from pydantic import BaseModel


class PdfParseSummary(BaseModel):
    page_count: int
    ocr_pages: list[int]
    unreadable_pages: list[int]


class ParsedPdf(BaseModel):
    markdown: str
    summary: PdfParseSummary
