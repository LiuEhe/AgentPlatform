"""Freezes a reviewed case and publishes its four downloadable artifacts."""

import asyncio
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from app.agents.due_diligence.credit import (
    reviewed_case_result,
    scoped_sources,
    validate_review_value,
)
from app.agents.due_diligence.nodes.analysis import report_analysis
from app.core.errors import AppError
from app.infrastructure.documents.due_diligence_report import TemplateError, render_documents
from app.infrastructure.due_diligence_store import (
    json_value,
    material_view,
    report_view,
    require_current,
    unavailable,
)
from app.services.client.due_diligence_material_service import publish_directory

ARTIFACTS = {
    "business": (
        "business.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "provenance": (
        "provenance.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "evidence": ("evidence.json", "application/json"),
    "bundle": ("bundle.zip", "application/zip"),
}


class DueDiligenceReportService:
    def __init__(self, store, files, *, template_root, operation):
        self.store = store
        self.files = files
        self.template_root = template_root
        self.operation = operation
        self.slots = asyncio.Semaphore(2)

    @staticmethod
    async def _previous(conn, case_id, request):
        existing = await conn.fetchrow(
            "SELECT * FROM due_diligence_reports WHERE session_id=$1 AND client_request_id=$2",
            case_id,
            request.client_request_id,
        )
        if existing and json_value(existing, "request") != request.model_dump(mode="json"):
            raise AppError("MESSAGE_CONFLICT", "请求标识已用于其他报告确认", 409)
        return existing

    @staticmethod
    def _require_review_revision(case, request):
        require_current(case, request.revision)
        if request.kind == "formal" and case["phase"] not in {"review", "generated"}:
            raise AppError("DUE_DILIGENCE_NOT_READY", "当前案件未达到所选报告的生成条件", 409)

    def _render(self, snapshot, directory, case_id):
        try:
            report = render_documents(snapshot, self.template_root)
        except TemplateError:
            raise AppError(
                "DUE_DILIGENCE_TEMPLATE_UNAVAILABLE", "银行报告模板不可用或版本校验失败", 503
            ) from None
        except ValueError:
            raise AppError("DUE_DILIGENCE_NOT_READY", "报告字段或证据需要重新核验", 409) from None
        (directory / "business.docx").write_bytes(report.business)
        (directory / "provenance.docx").write_bytes(report.provenance)
        (directory / "evidence.json").write_bytes(report.evidence)
        with ZipFile(directory / "bundle.zip", "w", ZIP_DEFLATED) as package:
            for variant in ("business", "provenance", "evidence"):
                name = ARTIFACTS[variant][0]
                package.write(directory / name, name)
            for source in snapshot["materials"]:
                material = source["id"]
                original = (
                    self.files.diligence_directory(case_id, UUID(material))
                    / f"source.{source['suffix']}"
                )
                try:
                    if original.is_symlink():
                        raise OSError
                    digest = hashlib.sha256()
                    with original.open("rb") as file:
                        with package.open(source["bundle_path"], "w") as output:
                            while chunk := file.read(1024 * 1024):
                                digest.update(chunk)
                                output.write(chunk)
                except OSError:
                    raise AppError("FILE_UNAVAILABLE", "报告引用的原件不可用", 503) from None
                if digest.hexdigest() != source["sha256"]:
                    raise AppError("FILE_UNAVAILABLE", "报告引用的原件无法通过版本校验", 503)
        if report.template_sha256 is None:
            return {"layout": "compact"}
        return {
            "template_sha256": report.template_sha256,
            "mapping_sha256": report.mapping_sha256,
            "contract_sha256": report.contract_sha256,
        }

    async def confirm(self, actor, case_id, request):
        async with self.operation(str(case_id)), self.slots:
            async with self.store.conversations.transaction(write=True) as conn:
                case = await self.store._case(conn, actor, case_id, write=True)
                previous = await self._previous(conn, case_id, request)
                if previous:
                    return report_view(previous), False
                self._require_review_revision(case, request)
                inputs = await conn.fetch(
                    """SELECT * FROM due_diligence_materials
                       WHERE session_id=$1 AND included ORDER BY created_at,id""",
                    case_id,
                )
                materials = [material_view(row, include_extraction=True) for row in inputs]
                result = reviewed_case_result(case, materials, json_value(case, "result"))
                if not result[f"{request.kind}_ready"]:
                    raise AppError(
                        "DUE_DILIGENCE_NOT_READY", "当前案件未达到所选报告的生成条件", 409
                    )
                version = await conn.fetchval(
                    "SELECT coalesce(max(version),0)+1 FROM due_diligence_reports "
                    "WHERE session_id=$1",
                    case_id,
                )
            snapshot = {
                **result,
                "version": version,
                "revision": request.revision,
                "company_name": case["company_name"],
                "amount_wan": str(case["amount_wan"]),
                "loan_type": case["loan_type"],
                "template_code": case["template_code"],
                "kind": request.kind,
                "confirmed_by": str(actor.user.user_id),
            }
            scoped = scoped_sources(result["evidence"], case["company_name"])
            accepted = {
                key: field
                for key, field in result["fields"].items()
                if field.get("confirmed")
                and field.get("value")
                and field.get("source") != "conflict"
                and (
                    validate_review_value(key, field["value"], field["evidence_ids"], scoped)
                    if field["evidence_ids"]
                    else request.kind == "draft" and field.get("source") == "manual"
                )
            }
            accepted.update(report_analysis(result, request.kind))
            evidence_ids = {item for field in accepted.values() for item in field["evidence_ids"]}
            issue_materials = {issue.get("material_id") for issue in result["issues"]}
            evidence = [
                item
                for item in scoped
                if result.get("analysis")
                or item["evidence_id"] in evidence_ids
                or item["material_id"] in issue_materials
                or item.get("field_key") == "申请人名称"
            ]
            originals = {item["material_id"] for item in evidence}
            snapshot.update(
                fields=accepted,
                evidence=evidence,
                materials=[
                    {
                        "file_name": row["file_name"],
                        "suffix": row["suffix"],
                        "sha256": row["sha256"],
                        "id": str(row["id"]),
                        "bundle_path": f"originals/{row['id']}/{row['file_name']}",
                    }
                    for row in inputs
                    if str(row["id"]) in originals
                ],
            )
            storage_id = uuid4()
            with TemporaryDirectory(prefix="credit-report-", dir=self.files.staging_root()) as work:
                directory = Path(work) / "report"
                directory.mkdir()
                metadata = await asyncio.to_thread(self._render, snapshot, directory, case_id)
                snapshot.update(metadata)
                async with self.store.conversations.transaction(write=True) as conn:
                    case = await self.store._case(conn, actor, case_id, write=True)
                    self._require_review_revision(case, request)
                    row = await conn.fetchrow(
                        """INSERT INTO due_diligence_reports
                           (session_id,version,client_request_id,request,snapshot,storage_id)
                           VALUES ($1,$2,$3,$4,$5,$6) RETURNING *""",
                        case_id,
                        version,
                        request.client_request_id,
                        request.model_dump_json(),
                        json.dumps(snapshot, ensure_ascii=False),
                        storage_id,
                    )
                    await conn.execute(
                        "UPDATE due_diligence_cases SET revision=revision+1, "
                        "phase=CASE WHEN phase='collecting' THEN phase ELSE 'generated' END "
                        "WHERE session_id=$1",
                        case_id,
                    )
                    await conn.execute(
                        "UPDATE chat_sessions SET updated_at=clock_timestamp() WHERE session_id=$1",
                        case_id,
                    )
                    publish_directory(
                        directory, self.files.diligence_directory(case_id, storage_id)
                    )
                    return report_view(row), True

    async def download(self, actor, case_id, version, variant):
        name, media_type = ARTIFACTS[variant]
        async with self.store.conversations.transaction() as conn:
            await self.store._case(conn, actor, case_id)
            storage_id = await conn.fetchval(
                "SELECT storage_id FROM due_diligence_reports WHERE session_id=$1 AND version=$2",
                case_id,
                version,
            )
            if storage_id is None:
                raise unavailable()
        path = self.files.diligence_directory(case_id, storage_id) / name
        if not path.is_file() or path.is_symlink():
            raise AppError("FILE_UNAVAILABLE", "报告文件不可用", 503)
        return path, f"授信尽调-v{version}-{name}", media_type
