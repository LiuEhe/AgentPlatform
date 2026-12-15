"""Authenticated case, evidence and report routes."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse

from app.agents.due_diligence.credit import MATERIAL_TYPES, SELECTABLE_MATERIAL_TYPES
from app.agents.due_diligence.nodes.credit_review import MANUAL_FIELD_KEYS
from app.api.identity.guard import actor
from app.core.errors import AppError
from app.schemas.conversation import RunView
from app.schemas.due_diligence import (
    AnalysisEdit,
    CaseCreate,
    CaseUpdate,
    MaterialType,
    MaterialUpdate,
    ReportConfirmation,
    ReviewUpdate,
    RunRequest,
)

router = APIRouter(prefix="/due-diligence/cases", tags=["due-diligence"])
PRIVATE_DOWNLOAD = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def service(request):
    instance = getattr(request.app.state, "due_diligence_service", None)
    if instance is None:
        raise AppError("SERVICE_NOT_READY", "尽调工作台尚未就绪", 503)
    return instance


def check_material_type(value):
    if value is not None and value not in SELECTABLE_MATERIAL_TYPES:
        raise AppError("INVALID_CONVERSATION_INPUT", "请选择当前可选的材料分类", 422)


@router.get("")
async def list_cases(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(None, max_length=512),
):
    return await service(request).store.list(actor(request), limit=limit, cursor=cursor)


@router.post("", status_code=201)
async def create_case(payload: CaseCreate, request: Request):
    return await service(request).store.create(actor(request), payload)


@router.get("/{case_id}")
async def read_case(case_id: UUID, request: Request):
    result = await service(request).read_case(actor(request), case_id)
    return {
        **result,
        "material_types": MATERIAL_TYPES,
        "selectable_material_types": SELECTABLE_MATERIAL_TYPES,
        "manual_field_keys": MANUAL_FIELD_KEYS,
    }


@router.patch("/{case_id}")
async def update_case(case_id: UUID, payload: CaseUpdate, request: Request):
    return await service(request).store.update(actor(request), case_id, payload)


@router.post("/{case_id}/materials", status_code=201)
async def upload_material(
    case_id: UUID,
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File()],
    type_id: Annotated[MaterialType | None, Form()] = None,
    replaces_material_id: Annotated[UUID | None, Form()] = None,
):
    service(request)
    try:
        check_material_type(type_id)
        result, created = await request.app.state.due_diligence_materials.upload(
            actor(request),
            case_id,
            file,
            type_id=type_id,
            replaces_material_id=replaces_material_id,
        )
        response.status_code = 201 if created else 200
        return result
    finally:
        await file.close()


@router.patch("/{case_id}/materials/{material_id}")
async def update_material(
    case_id: UUID, material_id: UUID, payload: MaterialUpdate, request: Request
):
    check_material_type(payload.type_id)
    return await service(request).store.change_material(
        actor(request), case_id, material_id, payload
    )


@router.get("/{case_id}/materials/{material_id}/{variant}")
async def read_material(
    case_id: UUID, material_id: UUID, variant: Literal["preview", "original"], request: Request
):
    service(request)
    current = actor(request)
    materials = request.app.state.due_diligence_materials
    if variant == "preview":
        return await materials.preview(current, case_id, material_id)
    path, name = await materials.original(current, case_id, material_id)
    return FileResponse(
        path, filename=name, media_type="application/octet-stream", headers=PRIVATE_DOWNLOAD
    )


@router.post("/{case_id}/runs", status_code=202, response_model=RunView)
async def start_run(case_id: UUID, payload: RunRequest, request: Request):
    return await service(request).start_run(actor(request), case_id, payload)


@router.patch("/{case_id}/review")
async def review_case(case_id: UUID, payload: ReviewUpdate, request: Request):
    return await service(request).save_review(actor(request), case_id, payload)


@router.get("/{case_id}/details/{kind}")
async def details(
    case_id: UUID,
    kind: Literal["transactions", "invoices"],
    revision: int,
    request: Request,
    offset: int = Query(0, ge=0, le=2147483647),
    limit: int = Query(50, ge=1, le=100),
):
    return await service(request).store.detail_page(
        actor(request), case_id, kind, revision, offset, limit
    )


@router.patch("/{case_id}/analysis")
async def edit_analysis(case_id: UUID, payload: AnalysisEdit, request: Request):
    return await service(request).edit_analysis(actor(request), case_id, payload)


@router.post("/{case_id}/reports", status_code=201)
async def confirm_report(
    case_id: UUID, payload: ReportConfirmation, request: Request, response: Response
):
    service(request)
    report, created = await request.app.state.due_diligence_reports.confirm(
        actor(request), case_id, payload
    )
    response.status_code = 201 if created else 200
    return report


@router.get("/{case_id}/reports/{version}/{variant}")
async def download_report(
    case_id: UUID,
    version: int,
    variant: Literal["business", "provenance", "evidence", "bundle"],
    request: Request,
):
    service(request)
    path, name, media_type = await request.app.state.due_diligence_reports.download(
        actor(request),
        case_id,
        version,
        variant,
    )
    return FileResponse(path, filename=name, media_type=media_type, headers=PRIVATE_DOWNLOAD)
