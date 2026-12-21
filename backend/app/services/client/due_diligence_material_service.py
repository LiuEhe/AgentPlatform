"""Owns upload staging, file access and local parsing for diligence cases."""

import asyncio
import hashlib
import os
import re
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from app.core.errors import AppError
from app.infrastructure.documents.due_diligence_materials import (
    parse_material,
    validate_material_signature,
)
from app.infrastructure.due_diligence_store import json_value, material_view
from app.nodes.document.parse import DocumentParseError
from app.schemas.due_diligence import (
    IMAGE_FORMATS,
    MATERIAL_FORMAT_HINT,
    MATERIAL_SUFFIXES,
    MAX_MATERIAL_BYTES,
)

CHUNK = 1024 * 1024


def safe_filename(value):
    name = re.sub(r"[\x00-\x1f\x7f]", "", (value or "").replace("\\", "/").split("/")[-1]).strip()
    if not name or len(name) > 200 or name in {".", ".."}:
        raise AppError("INVALID_CONVERSATION_INPUT", "材料文件名无效", 422)
    return name


def publish_directory(directory, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.rename(directory, destination)


class DueDiligenceMaterialService:
    def __init__(self, store, files):
        self.store = store
        self.files = files
        self._upload_slots = asyncio.Semaphore(2)
        self._parse_slots = asyncio.Semaphore(4)
        self._scan_slots = asyncio.Semaphore(2)

    async def upload(self, actor, case_id, upload, *, type_id, replaces_material_id):
        # Authenticate before allocating disk space for the original.
        await self.store.conversations.authorize(actor, str(case_id), agent_id="due_diligence")
        name = safe_filename(upload.filename)
        suffix = Path(name).suffix.lower().removeprefix(".")
        if suffix not in MATERIAL_SUFFIXES:
            raise AppError("UNSUPPORTED_DOCUMENT_TYPE", MATERIAL_FORMAT_HINT, 415)
        material_id = uuid4()
        digest = hashlib.sha256()
        size = 0
        async with self._upload_slots:
            with TemporaryDirectory(prefix="credit-", dir=self.files.staging_root()) as work:
                directory = Path(work) / "material"
                directory.mkdir()
                path = directory / f"source.{suffix}"
                with path.open("wb") as output:
                    while chunk := await upload.read(CHUNK):
                        size += len(chunk)
                        if size > MAX_MATERIAL_BYTES:
                            raise AppError("UPLOAD_TOO_LARGE", "单件材料超过 32 MiB", 413)
                        digest.update(chunk)
                        output.write(chunk)
                if not size:
                    raise AppError("INVALID_CONVERSATION_INPUT", "材料为空", 422)
                try:
                    await asyncio.to_thread(validate_material_signature, path, suffix)
                except DocumentParseError as error:
                    status = 413 if error.code == "UPLOAD_TOO_LARGE" else 415
                    raise AppError(error.code, error.message, status) from None
                destination = self.files.diligence_directory(case_id, material_id)

                async def publish():
                    # Rename within the storage volume before committing visibility.
                    publish_directory(directory, destination)

                return await self.store.add_material(
                    actor,
                    case_id,
                    {
                        "id": material_id,
                        "file_name": name,
                        "suffix": suffix,
                        "size_bytes": size,
                        "sha256": digest.hexdigest(),
                        "type_id": type_id,
                        "replaces_material_id": replaces_material_id,
                    },
                    publish,
                )

    async def parse(self, case_id, material):
        from uuid import UUID

        suffix = material["suffix"]
        path = self.files.diligence_directory(case_id, UUID(material["id"])) / f"source.{suffix}"
        if not path.is_file() or path.is_symlink():
            raise DocumentParseError("FILE_UNAVAILABLE", "原件不可用")

        with ExitStack() as pending_slots:
            if suffix in IMAGE_FORMATS or suffix == "pdf":
                await self._scan_slots.acquire()
                pending_slots.callback(self._scan_slots.release)
            await self._parse_slots.acquire()
            pending_slots.callback(self._parse_slots.release)
            work = asyncio.create_task(
                asyncio.to_thread(
                    parse_material, path, suffix=suffix, vision=material.get("vision", False)
                )
            )
            allocated_slots = pending_slots.pop_all()

        def finish(completed):
            allocated_slots.close()
            if not completed.cancelled():
                completed.exception()

        work.add_done_callback(finish)
        # A cancelled case stops waiting, while its running parser still occupies a CPU slot.
        return await asyncio.shield(work)

    async def original(self, actor, case_id, material_id):
        row = await self.store.material(actor, case_id, material_id)
        path = self.files.diligence_directory(case_id, material_id) / f"source.{row['suffix']}"
        if not path.is_file() or path.is_symlink():
            raise AppError("FILE_UNAVAILABLE", "原件不可用", 503)
        return path, row["file_name"]

    async def preview(self, actor, case_id, material_id):
        row = await self.store.material(actor, case_id, material_id)
        blocks = json_value(row, "blocks")
        if not blocks and row["suffix"] not in IMAGE_FORMATS:
            try:
                blocks = await self.parse(case_id, material_view(row))
            except DocumentParseError as error:
                raise AppError(error.code, "无法预览材料，请检查文件或下载原件查看", 422) from None
        return {
            "material_id": str(material_id),
            "status": row["status"],
            "error": row["error"],
            "blocks": blocks,
        }
