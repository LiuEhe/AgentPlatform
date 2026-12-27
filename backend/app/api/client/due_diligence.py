"""Authenticated case, evidence and report routes."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse

from app.agents.due_diligence.credit import MATERIAL_TYPES, SELECTABLE_MATERIAL_TYPES
from app.api.identity.guard import actor
from app.core.errors import AppError
from app.schemas.conversation import RunView
from app.schemas.due_diligence import (
    BankQuery,
    BusinessQuery,
    CaseCreate,
    CaseUpdate,
    CreditQuery,
    DiligenceQuery,
    DraftUpdate,
    MaterialType,
    MaterialUpdate,
    ReportRequest,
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
    case = await service(request).store.create(actor(request), payload)
    return await read_case(UUID(case["id"]), request)


@router.get("/{case_id}")
async def read_case(case_id: UUID, request: Request):
    result = await service(request).read_case(actor(request), case_id)
    return {
        **result,
        "material_types": MATERIAL_TYPES,
        "selectable_material_types": SELECTABLE_MATERIAL_TYPES,
    }


@router.patch("/{case_id}")
async def update_case(case_id: UUID, payload: CaseUpdate, request: Request):
    await service(request).store.update(actor(request), case_id, payload)
    return await read_case(case_id, request)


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


@router.post("/{case_id}/review-items")
async def query_transactions(
    case_id: UUID,
    payload: BankQuery | BusinessQuery | CreditQuery | DiligenceQuery,
    request: Request,
):
    if isinstance(payload, DiligenceQuery):
        return await service(request).review_page(actor(request), case_id, payload)
    if isinstance(payload, CreditQuery):
        return await service(request).credit_items(actor(request), case_id, payload)
    if isinstance(payload, BusinessQuery):
        return await service(request).business_items(actor(request), case_id, payload)
    return await service(request).query_transactions(actor(request), case_id, payload)


@router.get("/{case_id}/review-items")
async def review_items(
    case_id: UUID,
    request: Request,
    revision: Annotated[int, Query(ge=0)],
    kind: Literal["overview", "vat", "cit", "payments", "checks"] = "overview",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 25,
    selection: Annotated[str | None, Query(max_length=7000)] = None,
):
    return await service(request).review_items(
        actor(request), case_id, revision, kind, page, size, selection
    )


@router.patch("/{case_id}/draft")
async def save_draft(case_id: UUID, payload: DraftUpdate, request: Request):
    return await service(request).save_draft(actor(request), case_id, payload)


@router.post("/{case_id}/reports", response_class=Response)
async def generate_report(case_id: UUID, payload: ReportRequest, request: Request):
    service(request)
    data = await request.app.state.due_diligence_reports.generate(actor(request), case_id, payload)
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={**PRIVATE_DOWNLOAD, "Content-Disposition": 'attachment; filename="report.docx"'},
    )
