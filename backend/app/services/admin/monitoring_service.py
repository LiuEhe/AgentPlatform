"""查询后台调用概况和仅含元数据的调用记录。"""

from datetime import timedelta
from uuid import UUID

from app.core.errors import AppError
from app.infrastructure.identity.pagination import page_cursor, read_cursor
from app.schemas.agent import (
    AgentInvocationPage,
    AgentInvocationView,
    InvocationBucket,
    InvocationErrorCount,
    InvocationFilters,
    MonitoringOverview,
)


class AdminMonitoringService:
    def __init__(self, store, *, observer_configured: bool):
        self._store = store
        self._observer_configured = observer_configured

    async def overview(self, filters: InvocationFilters) -> MonitoringOverview:
        default_window = filters.started_from is None and filters.started_to is None
        bucket = "hour" if default_window else "day"
        if filters.started_from and filters.started_to:
            if filters.started_to - filters.started_from <= timedelta(days=3):
                bucket = "hour"
        counts, errors, timeline = await self._store.overview(
            filters, bucket, default_window=default_window,
        )
        completed = counts["succeeded"] + counts["failed"]
        return MonitoringOverview(
            observer_configured=self._observer_configured,
            success_rate=counts["succeeded"] / completed if completed else None,
            errors=[InvocationErrorCount(**row) for row in errors],
            timeline=[InvocationBucket(**row) for row in timeline],
            **counts,
        )

    async def list_invocations(
        self, filters: InvocationFilters, *, cursor: str | None, limit: int,
    ) -> AgentInvocationPage:
        rows = await self._store.list_invocations(
            filters, before=read_cursor(cursor, "started_at", "invocation_id"), limit=limit + 1,
        )
        return AgentInvocationPage(
            items=[AgentInvocationView(**row) for row in rows[:limit]],
            next_cursor=page_cursor(rows, limit, "started_at", "invocation_id"),
        )

    async def get_invocation(self, invocation_id: UUID) -> AgentInvocationView:
        row = await self._store.get_invocation(invocation_id)
        if row is None:
            raise AppError("AGENT_INVOCATION_NOT_FOUND", "调用记录不存在", 404)
        return AgentInvocationView(**row)
