"""目录来源、同步预览及批次确认接口。"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.api.admin.permissions import require_permission
from app.api.identity.guard import actor, payload
from app.schemas.admin import DirectoryApplyRequest, DirectoryBatchView, DirectoryItemView

router = APIRouter(prefix="/user-sync", tags=["admin-user-sync"])
read_access = Depends(require_permission("sync.read"))
write_access = Depends(require_permission("sync.manage"))


class BatchPage(BaseModel):
    items: list[DirectoryBatchView]
    next_cursor: str | None


class ItemPage(BaseModel):
    items: list[DirectoryItemView]
    next_cursor: str | None


@router.get("/source", dependencies=[read_access])
async def source_status(request: Request):
    return request.app.state.user_sync_service.source_status()


@router.get("/batches", response_model=BatchPage, dependencies=[read_access])
async def list_batches(request: Request, limit: int = Query(20, ge=1, le=100),
                       cursor: str | None = None):
    return await request.app.state.user_sync_service.list_batches(limit, cursor)


@router.post(
    "/batches", response_model=DirectoryBatchView, status_code=201, dependencies=[write_access],
)
async def create_batch(request: Request):
    return await request.app.state.user_sync_service.preview(actor(request))


@router.get("/batches/{batch_id}", response_model=DirectoryBatchView, dependencies=[read_access])
async def read_batch(request: Request, batch_id: UUID):
    return await request.app.state.user_sync_service.read_batch(batch_id)


@router.get("/batches/{batch_id}/items", response_model=ItemPage, dependencies=[read_access])
async def list_items(request: Request, batch_id: UUID, limit: int = Query(20, ge=1, le=100),
                     cursor: str | None = None):
    return await request.app.state.user_sync_service.list_items(batch_id, limit, cursor)


@router.post(
    "/batches/{batch_id}/apply", response_model=DirectoryBatchView, dependencies=[write_access],
)
async def apply_batch(request: Request, batch_id: UUID):
    data = await payload(request, DirectoryApplyRequest)
    return await request.app.state.user_sync_service.apply(actor(request), batch_id, data)
