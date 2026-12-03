"""后台调用概况、分页与详情 API。"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from app.api.admin.permissions import require_permission
from app.core.errors import AppError
from app.schemas.agent import (
    AgentInvocationPage,
    AgentInvocationView,
    InvocationFilters,
    MonitoringOverview,
)

router = APIRouter(
    tags=["admin-monitoring"], dependencies=[Depends(require_permission("monitoring.read"))],
)


class InvocationQuery(InvocationFilters):
    limit: int = Field(default=20, ge=1, le=100)
    cursor: str | None = Field(default=None, min_length=1, max_length=256)


def _service(request: Request):
    service = getattr(request.app.state, "monitoring_service", None)
    if service is None:
        raise AppError("SERVICE_NOT_READY", "运行监控尚未就绪", 503)
    return service


@router.get("/monitoring/overview")
async def overview(
    request: Request, filters: Annotated[InvocationFilters, Query()],
) -> MonitoringOverview:
    return await _service(request).overview(filters)


@router.get("/monitoring/invocations")
async def list_invocations(
    request: Request, filters: Annotated[InvocationQuery, Query()],
) -> AgentInvocationPage:
    return await _service(request).list_invocations(
        filters, cursor=filters.cursor, limit=filters.limit,
    )


@router.get("/monitoring/invocations/{invocation_id}")
async def get_invocation(request: Request, invocation_id: UUID) -> AgentInvocationView:
    return await _service(request).get_invocation(invocation_id)
