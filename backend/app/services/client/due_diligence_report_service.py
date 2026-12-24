"""Render a revision-checked Word document without archiving copies."""

import asyncio
from datetime import date
from hashlib import sha256
from uuid import UUID

from app.agents.due_diligence.credit import reviewed_case_result
from app.core.errors import AppError
from app.infrastructure.documents.due_diligence_report import (
    PHOTOS,
    TemplateError,
    assets,
    layout,
    render_document,
)
from app.schemas.due_diligence import IMAGE_FORMATS
from app.services.client.due_diligence_service import draft_view


class DueDiligenceReportService:
    def __init__(self, store, files, *, template_root, operation):
        self.store = store
        self.files = files
        self.template_root = template_root
        self.operation = operation
        self.slots = asyncio.Semaphore(2)

    def _load(self):
        try:
            data = assets(self.template_root)
            return data, layout(*data)
        except TemplateError as exc:
            raise AppError(
                "DUE_DILIGENCE_TEMPLATE_UNAVAILABLE", "银行模板不可用或版本校验失败", 503
            ) from exc

    async def form(self):
        return (await asyncio.to_thread(self._load))[1]

    def _render(self, case_id, case):
        data, form = self._load()
        values = draft_view(case, form["slots"])["draft"]["values"]
        ids = {values[k] for k in PHOTOS if values.get(k)}
        images = {}
        try:
            for item in case["materials"]:
                mid = item["id"]
                if mid in ids and item["included"] and item["suffix"] in IMAGE_FORMATS:
                    path = (
                        self.files.diligence_directory(case_id, UUID(mid))
                        / f"source.{item['suffix']}"
                    )
                    if path.is_symlink():
                        raise ValueError
                    content = path.read_bytes()
                    if sha256(content).hexdigest() != item["sha256"]:
                        raise ValueError
                    images[mid] = content
            if ids != images.keys():
                raise ValueError
            return render_document(*data, values, images)
        except TemplateError as exc:
            raise AppError("DUE_DILIGENCE_TEMPLATE_UNAVAILABLE", "模板结构异常", 503) from exc
        except (ValueError, OSError) as exc:
            raise AppError("FILE_UNAVAILABLE", "请核对现场照片和草稿内容", 503) from exc

    async def generate(self, actor, case_id, request):
        async with self.operation(str(case_id)), self.slots:
            started = date.today()
            case = await self.store.read(actor, case_id, reviewed_case_result)
            if case["revision"] != request.revision:
                raise AppError("DUE_DILIGENCE_STALE", "请刷新后再下载", 409)
            data = await asyncio.to_thread(self._render, case_id, case)
            async with self.store.conversations.transaction() as conn:
                current = await self.store._case(conn, actor, case_id)
                if current["revision"] != request.revision or date.today() != started:
                    raise AppError(
                        "DUE_DILIGENCE_STALE", "报告生成期间草稿已变更，请刷新后重试", 409
                    )
            return data
