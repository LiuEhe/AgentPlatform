"""接收、解析并持久化会话附件。"""

import asyncio
import logging
from pathlib import PureWindowsPath
from time import monotonic
from uuid import uuid4

from app.core.errors import AppError
from app.core.observability import request_log_suffix
from app.nodes.document.parse import DocumentParseError, attachment_format, parse_docx
from app.nodes.document.pdf import parse_pdf
from app.nodes.document.pptx import parse_pptx
from app.nodes.document.xlsx import parse_xlsx
from app.schemas.conversation_session import SessionFile
from app.schemas.conversation_turn import TurnDocument

logger = logging.getLogger(__name__)


class ConversationUploadService:
    def __init__(self, settings, *, store, active_runs, files, check_open, pandoc=None):
        self.settings = settings
        self._store, self._active = store, active_runs
        self._files = files
        self._check_open = check_open
        self._pandoc = pandoc
        self._parse_slots = asyncio.Semaphore(2)
        self._uploads: dict[str, asyncio.Task] = {}

    def in_progress(self, session_id: str) -> bool:
        return session_id in self._uploads

    def pending_tasks(self) -> tuple[asyncio.Task, ...]:
        return tuple(self._uploads.values())

    async def _parse_upload(self, filename: str, content: bytes):
        if not content:
            raise AppError("EMPTY_DOCUMENT", "文档内容为空", 422)
        if len(content) > self.settings.max_upload_bytes:
            raise AppError("UPLOAD_TOO_LARGE", "文件超过大小限制", 413)
        try:
            document_format = attachment_format(filename)
            max_chars = self.settings.max_review_chars
            summary = None
            if document_format == "pptx":
                if self._pandoc is None:
                    raise AppError("DOCUMENT_PARSER_UNAVAILABLE", "演示文稿解析暂不可用", 503)
                markdown = await parse_pptx(content, max_chars=max_chars, pandoc=self._pandoc)
            else:
                parser = {"docx": parse_docx, "pdf": parse_pdf, "xlsx": parse_xlsx}[document_format]
                task = asyncio.create_task(asyncio.to_thread(parser, content, max_chars=max_chars))
                markdown = await self._wait_parser(task)
                if document_format == "pdf":
                    summary = markdown.summary
                    markdown = markdown.markdown
        except DocumentParseError as exc:
            status = {
                "UPLOAD_TOO_LARGE": 413, "REVIEW_CONTENT_TOO_LONG": 413,
                "UNSUPPORTED_DOCUMENT_TYPE": 415, "DOCUMENT_PARSER_UNAVAILABLE": 503,
                "DOCUMENT_PARSE_TIMEOUT": 504,
            }.get(exc.code, 422)
            raise AppError(exc.code, exc.message, status) from exc
        name = " ".join(filename.replace("\\", "/").split("/")[-1].split())[:200]
        document = TurnDocument(
            id=str(uuid4()), filename=name or f"文档.{document_format}", markdown=markdown,
        )
        return document, document_format, summary

    @staticmethod
    async def _wait_parser(task):
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            # 解析线程或子进程退出前仍占有解析额度。
            while not task.done():
                try:
                    await asyncio.wait((task,))
                except asyncio.CancelledError:
                    continue
            if not task.cancelled():
                task.exception()
            raise

    async def upload(self, actor, session_id: str, filename: str, content: bytes):
        await self._store.authorize(actor, session_id)
        self._check_open()
        async with self._active.operation(session_id):
            self._check_open()
            if self.in_progress(session_id):
                raise AppError("CONVERSATION_BUSY", "请等待当前上传完成", 409)
            self._active.reserve(len(content))
            self._uploads[session_id] = asyncio.current_task()
        started = monotonic()
        log_context = f"会话 ID={session_id}{request_log_suffix()}"
        logger.info(
            "会话附件上传开始 | 文件名=%r | 大小=%d 字节 | %s",
            PureWindowsPath(filename).name[:200] or "未命名", len(content), log_context,
        )
        try:
            page = await self._store.read(actor, session_id)
            self._check_open()
            if page.active_run_id:
                raise AppError("CONVERSATION_BUSY", "请等待当前操作完成", 409)
            cancelled = asyncio.Event()
            task = asyncio.create_task(
                self._save_upload(actor, session_id, page, filename, content, cancelled)
            )
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                cancelled.set()
                # 文件写入与解析线程无法强制终止，反复取消也必须等待清理结束。
                while not task.done():
                    try:
                        await asyncio.wait((task,))
                    except asyncio.CancelledError:
                        continue
                if not task.cancelled():
                    task.exception()
                raise
        except AppError as exc:
            logger.warning(
                "会话附件上传失败，用时 %.1f 秒 | 错误码=%s | %s",
                monotonic() - started, exc.code, log_context,
            )
            raise
        except asyncio.CancelledError:
            logger.info(
                "会话附件上传请求已取消，用时 %.1f 秒 | %s",
                monotonic() - started, log_context,
            )
            raise
        except Exception as exc:
            logger.error("会话附件上传异常 | 异常类型=%s | %s", type(exc).__name__, log_context)
            raise
        finally:
            self._active.release(len(content))
            self._uploads.pop(session_id, None)

    async def _save_upload(self, actor, session_id, page, filename, content, cancelled):
        staged, paths, document = None, None, None
        confirmed = False
        try:
            async with self._parse_slots:
                document, document_format, pdf_summary = await self._parse_upload(filename, content)
                self._check_open()
                if cancelled.is_set():
                    raise asyncio.CancelledError
                if len(page.files) >= 8 or (
                    sum(f.content_chars for f in page.files) + len(document.markdown) > 100000
                ):
                    raise AppError("CONVERSATION_CAPACITY", "会话材料超过限制", 413)
                staged = await asyncio.to_thread(
                    self._files.stage,
                    page.summary.agent_id,
                    session_id,
                    document.id,
                    content,
                    document.markdown,
                    document_format=document_format,
                    pdf_summary=pdf_summary,
                )
                if cancelled.is_set():
                    raise asyncio.CancelledError
                paths = await asyncio.to_thread(self._files.publish, staged)
                if cancelled.is_set():
                    raise asyncio.CancelledError
                metadata = SessionFile(
                    file_id=document.id, session_id=session_id, original_name=document.filename,
                    source_path=paths.source_path, content_path=paths.content_path,
                    size_bytes=len(content), content_chars=len(document.markdown),
                )
                saved = await self._store.add_file(actor, session_id, metadata)
                confirmed = True
                logger.info(
                    "会话附件已保存 | 附件 ID=%s | 类型=%s | 会话 ID=%s%s",
                    document.id, document_format, session_id, request_log_suffix(),
                )
                return saved
        finally:
            if paths and not confirmed:
                try:
                    await self._store.get_file(actor.user.user_id, session_id, document.id)
                except AppError as exc:
                    if exc.code == "MATERIAL_NOT_FOUND":
                        await asyncio.to_thread(self._files.discard_published, paths)
                    else:
                        logger.warning(
                            "无法确认附件上传记录已保存 | 附件 ID=%s",
                            document.id,
                        )
                except Exception as exc:
                    # An unknown commit outcome must keep the published file.
                    logger.warning(
                        "无法确认附件上传记录已保存 | 附件 ID=%s | 异常类型=%s",
                        document.id, type(exc).__name__,
                    )
            if staged:
                await asyncio.to_thread(self._files.discard_staged, staged)
