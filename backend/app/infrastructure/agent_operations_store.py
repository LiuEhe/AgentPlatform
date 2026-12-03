"""持久化智能体目录状态和调用的关联元数据。"""

from app.core.errors import AppError
from app.infrastructure.database import BaseDatabase
from app.schemas.agent import AgentInvocation, InvocationFilters

_AGENT_COLUMNS = "agent_id, name, description, enabled, updated_at"
_INVOCATION_COLUMNS = """
    invocation_id, parent_invocation_id, session_id, run_id, request_id, trace_id,
    agent_id, model_id, entry, status, error_code, started_at, finished_at,
    CASE WHEN finished_at IS NOT NULL THEN
        GREATEST(0, floor(EXTRACT(EPOCH FROM finished_at - started_at) * 1000))::bigint
    END AS duration_ms
"""
_INVOCATION_FILTERS = """
    ($1::timestamptz IS NULL OR started_at >= $1)
    AND ($2::timestamptz IS NULL OR started_at < $2)
    AND ($3::text IS NULL OR agent_id = $3)
    AND ($4::text IS NULL OR model_id = $4)
    AND ($5::text IS NULL OR status = $5)
    AND ($6::text IS NULL OR entry = $6)
    AND ($7::uuid IS NULL OR invocation_id = $7)
    AND ($8::text IS NULL OR request_id = $8)
    AND ($9::text IS NULL OR trace_id = $9)
    AND ($10::uuid IS NULL OR session_id = $10)
    AND ($11::uuid IS NULL OR run_id = $11)
    AND ($12::uuid IS NULL OR parent_invocation_id = $12)
    AND ($13::text IS NULL OR error_code = $13)
"""
_STATUS_COUNTS = """
    count(*) AS total,
    count(*) FILTER (WHERE status='running') AS running,
    count(*) FILTER (WHERE status='succeeded') AS succeeded,
    count(*) FILTER (WHERE status='failed') AS failed,
    count(*) FILTER (WHERE status='cancelled') AS cancelled,
    count(*) FILTER (WHERE status='interrupted') AS interrupted
"""


def _filter_parameters(filters: InvocationFilters):
    return (
        filters.started_from, filters.started_to, filters.agent_id, filters.model_id,
        filters.status, filters.entry, filters.invocation_id, filters.request_id,
        filters.trace_id, filters.session_id, filters.run_id, filters.parent_invocation_id,
        filters.error_code,
    )


async def require_enabled_agent(conn, agent_id: str, *, lock: bool = False) -> None:
    # FOR SHARE 与启停更新互斥，消息入队的事务保留该锁直到提交。
    enabled = await conn.fetchval(
        "SELECT enabled FROM agents WHERE agent_id=$1" + (" FOR SHARE" if lock else ""), agent_id,
    )
    if enabled is None:
        raise AppError("AGENT_NOT_FOUND", "请求的智能体不存在", 404)
    if not enabled:
        raise AppError("AGENT_DISABLED", "该智能体已停用", 409)


class AgentOperationsStore(BaseDatabase):
    async def list_agents(self):
        return [dict(row) for row in await self.fetch(
            f"SELECT {_AGENT_COLUMNS} FROM agents ORDER BY agent_id"
        )]

    @staticmethod
    async def lock_agent(tx, agent_id):
        row = await tx.fetchrow(
            f"SELECT {_AGENT_COLUMNS} FROM agents WHERE agent_id=$1 FOR UPDATE", agent_id,
        )
        if row is None:
            raise AppError("AGENT_NOT_FOUND", "请求的智能体不存在", 404)
        return row

    @staticmethod
    async def update_enabled(tx, agent_id, enabled):
        return await tx.fetchrow(
            f"UPDATE agents SET enabled=$2, updated_at=clock_timestamp() WHERE agent_id=$1 "
            f"RETURNING {_AGENT_COLUMNS}", agent_id, enabled,
        )

    async def require_enabled(self, agent_id: str) -> None:
        await require_enabled_agent(self, agent_id)

    async def begin(self, invocation: AgentInvocation) -> None:
        await self.execute(
            """INSERT INTO agent_invocations (
                invocation_id, parent_invocation_id, session_id, run_id, request_id,
                trace_id, agent_id, model_id, entry, status, started_at
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,'running',clock_timestamp())""",
            invocation.invocation_id, invocation.parent_invocation_id, invocation.session_id,
            invocation.run_id, invocation.request_id, invocation.trace_id, invocation.agent_id,
            invocation.model_id, invocation.entry,
        )

    async def finish(self, invocation_id, status, error_code):
        await self.execute(
            """UPDATE agent_invocations SET status=$2, error_code=$3, finished_at=clock_timestamp()
               WHERE invocation_id=$1 AND status='running'""",
            invocation_id, status, error_code,
        )

    async def recover_interrupted(self):
        await self.execute(
            """UPDATE agent_invocations SET status='interrupted',
                   error_code='AGENT_INVOCATION_INTERRUPTED', finished_at=clock_timestamp()
               WHERE status='running'"""
        )

    async def overview(self, filters: InvocationFilters, bucket, *, default_window):
        async with self.transaction() as tx:
            if default_window:
                start = await tx.fetchval("SELECT statement_timestamp() - interval '24 hours'")
                filters = filters.model_copy(update={"started_from": start})
            parameters = _filter_parameters(filters)
            totals = await tx.fetchrow(
                f"""SELECT {_STATUS_COUNTS},
                       count(*) FILTER (WHERE entry != 'child') AS root_count,
                       count(*) FILTER (WHERE entry = 'child') AS child_count,
                       round(percentile_cont(0.95) WITHIN GROUP (ORDER BY GREATEST(
                           0, EXTRACT(EPOCH FROM finished_at - started_at) * 1000
                       )) FILTER (WHERE status IN ('succeeded', 'failed')))::bigint
                           AS p95_duration_ms
                   FROM agent_invocations WHERE {_INVOCATION_FILTERS}""",
                *parameters,
            )
            errors = await tx.fetch(
                f"""SELECT error_code, count(*) AS count FROM agent_invocations
                    WHERE {_INVOCATION_FILTERS} AND error_code IS NOT NULL
                    GROUP BY error_code ORDER BY count DESC, error_code""",
                *parameters,
            )
            timeline = await tx.fetch(
                f"""SELECT date_trunc($14,started_at,'UTC') AS started_at, {_STATUS_COUNTS}
                    FROM agent_invocations WHERE {_INVOCATION_FILTERS}
                    GROUP BY 1 ORDER BY 1""",
                *parameters, bucket,
            )
        return totals, errors, timeline

    async def list_invocations(self, filters: InvocationFilters, *, before, limit):
        started_at, invocation_id = before
        return await self.fetch(
            f"""SELECT {_INVOCATION_COLUMNS} FROM agent_invocations
               WHERE {_INVOCATION_FILTERS}
                 AND ($14::timestamptz IS NULL OR (started_at, invocation_id) < ($14,$15::uuid))
               ORDER BY started_at DESC, invocation_id DESC LIMIT $16""",
            *_filter_parameters(filters), started_at, invocation_id, limit,
        )

    async def get_invocation(self, invocation_id):
        return await self.fetchrow(
            f"SELECT {_INVOCATION_COLUMNS} FROM agent_invocations WHERE invocation_id=$1",
            invocation_id,
        )
