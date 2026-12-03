"""协调 DOCX 读取、请求校验和制度审核运行时。"""

import asyncio
import logging
import re
from pathlib import Path
from time import monotonic

from app.agents.institution_review.adapter import INSTITUTION_REVIEW_AGENT_ID
from app.agents.institution_review.schemas import ReviewMode
from app.core.config import Settings
from app.core.errors import AppError
from app.core.observability import NullObserver, observation_attributes
from app.nodes.document.parse import DocumentParseError, parse_docx
from app.runtime.agent_runtime import AgentRuntime

logger = logging.getLogger(__name__)
_TITLE_PATTERN = re.compile(r"^\s{0,3}#\s+(.+?)\s*$", re.MULTILINE)
_STRUCTURAL_HEADING_PATTERN = re.compile(r"^第[一二三四五六七八九十百千万零〇两0-9]+(?:章|节|条)")


class ReviewService:
    """执行上传制度的读取、校验和同步审核。"""

    def __init__(
        self, settings: Settings, runtime: AgentRuntime, *,
        observer=None, parse_concurrency: int = 2,
    ) -> None:
        self._settings = settings
        self._runtime = runtime
        self._observer = observer or NullObserver()
        self._parse_slots = asyncio.Semaphore(parse_concurrency)
        self._parsing: set[asyncio.Task[str]] = set()
        self._closed = False

    async def aclose(self) -> None:
        self._closed = True
        await asyncio.gather(*self._parsing, return_exceptions=True)

    async def _read_document(self, filename: str, content: bytes, *, label: str) -> str:
        """对草稿和标准分别应用同样的文件及正文限制。"""
        if Path(filename).suffix.casefold() != ".docx":
            raise AppError("UNSUPPORTED_DOCUMENT_TYPE", f"{label}只支持 .docx 文件", 415)
        if not content:
            raise AppError("EMPTY_DOCUMENT", f"{label}内容为空", 422)
        if len(content) > self._settings.max_upload_bytes:
            raise AppError("UPLOAD_TOO_LARGE", f"{label}超过大小限制", 413)

        async with self._parse_slots:
            if self._closed:
                raise AppError("SERVICE_NOT_READY", "审核服务正在关闭", 503)
            with self._observer.scope("document.parse"):
                worker = asyncio.create_task(asyncio.to_thread(
                    parse_docx, content, max_chars=self._settings.max_review_chars,
                ))
                self._parsing.add(worker)
                try:
                    return await asyncio.shield(worker)
                except asyncio.CancelledError:
                    # Once started, the conversion owns its slot until the thread exits.
                    while not worker.done():
                        try:
                            await asyncio.wait((worker,))
                        except asyncio.CancelledError:
                            continue
                    if not worker.cancelled():
                        worker.exception()
                    raise
                except DocumentParseError as exc:
                    status = 413 if exc.code == "UPLOAD_TOO_LARGE" else 422
                    raise AppError(exc.code, f"{label}：{exc.message}", status) from exc
                finally:
                    self._parsing.discard(worker)

    async def review_document(
        self,
        filename: str,
        content: bytes,
        *,
        review_mode: ReviewMode = ReviewMode.KNOWLEDGE_BASE,
        standard_filename: str | None = None,
        standard_content: bytes | None = None,
        model_id: str | None = None,
    ) -> str:
        """校验并转换两种模式的文档，然后调用通用运行时。"""
        started_at = monotonic()
        try:
            mode = ReviewMode(review_mode)
        except ValueError as exc:
            raise AppError("INVALID_REVIEW_INPUT", "审核方式无效", 422) from exc
        mode_label = "标准文档对比" if mode == ReviewMode.STANDARD_DOCUMENT else "知识库审核"
        if mode == ReviewMode.STANDARD_DOCUMENT:
            if not standard_filename or standard_content is None:
                raise AppError("STANDARD_DOCUMENT_REQUIRED", "请上传标准文档", 422)
        elif standard_filename is not None or standard_content is not None:
            raise AppError("INVALID_REVIEW_INPUT", "知识库模式不能附带标准文档", 422)

        if model_id is not None and not any(
            entry.id == model_id and entry.review for entry in self._settings.model_options()
        ):
            raise AppError("MODEL_SELECTION_INVALID", "所选模型不适用于制度审核，请重新选择", 422)
        await self._runtime.require_enabled(INSTITUTION_REVIEW_AGENT_ID)

        log_context = f"方式={mode_label}"
        if request_id := observation_attributes.get().get("request_id"):
            log_context += f" | 请求 ID={request_id}"
        logger.info("制度审核开始 | %s", log_context)
        try:
            markdown = await self._read_document(filename, content, label="制度草稿")
            payload: dict[str, object] = {}
            if mode == ReviewMode.STANDARD_DOCUMENT:
                standard_markdown = await self._read_document(
                    standard_filename,
                    standard_content,
                    label="标准文档",
                )
                payload.update(
                    review_mode=mode.value,
                    standard_name=" ".join(Path(standard_filename).name.split())[:200],
                    standard_content=standard_markdown,
                )

            title_match = _TITLE_PATTERN.search(markdown)
            document_title = title_match.group(1).strip() if title_match else ""
            if document_title and _STRUCTURAL_HEADING_PATTERN.match(document_title):
                document_title = ""
            title = " ".join((document_title or Path(filename).stem).split())[:200]
            title = title or "未命名制度"
            if document_title and document_title != title:
                payload["document_title"] = document_title
            payload.update(title=title, content=markdown)

            if self._closed:
                raise AppError("SERVICE_NOT_READY", "审核服务正在关闭", 503)

            execution = await self._runtime.invoke(
                INSTITUTION_REVIEW_AGENT_ID,
                payload,
                model_id=model_id,
            )
            report = execution.output
            if not isinstance(report, str):
                raise AppError("AGENT_OUTPUT_INVALID", "制度审核未返回 Markdown 报告", 502)
        except asyncio.CancelledError:
            logger.info("制度审核取消，用时 %.1f 秒 | %s", monotonic() - started_at, log_context)
            raise
        except AppError as exc:
            logger.warning(
                "制度审核失败，用时 %.1f 秒 | %s | 错误码=%s",
                monotonic() - started_at,
                log_context,
                exc.code,
            )
            raise

        logger.info("制度审核完成，用时 %.1f 秒 | %s", monotonic() - started_at, log_context)
        return report
