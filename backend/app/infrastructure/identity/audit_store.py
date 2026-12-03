"""管理事件与对应的业务改动同事务提交。"""

import json
from uuid import uuid4

from app.core.observability import observation_attributes
from app.infrastructure.identity.pagination import page_cursor, read_cursor
from app.schemas.admin_access import AuditEvent


async def append_audit(tx, actor, action, target_type, target_id, changes=None):
    request_id = observation_attributes.get().get("request_id") or str(uuid4())
    await tx.execute(
        "INSERT INTO admin_audit_events(event_id, occurred_at, actor_user_id, action, "
        "target_type, target_id, request_id, changes) "
        "VALUES($1, clock_timestamp(), $2, $3, $4, $5, $6, $7::jsonb)",
        uuid4(), actor.user.user_id, action, target_type, str(target_id), request_id,
        json.dumps(changes or {}, ensure_ascii=False),
    )


async def audit_page(
    tx, *, limit, cursor, actor_user_id, action, target_type, target_id, start, end,
):
    stamp, last_id = read_cursor(cursor, "occurred_at", "event_id")
    rows = await tx.fetch(
        "SELECT * FROM admin_audit_events WHERE ($1::timestamptz IS NULL "
        "OR (occurred_at,event_id)<($1,$2::uuid)) "
        "AND ($3::uuid IS NULL OR actor_user_id=$3) AND ($4::text IS NULL OR action=$4) "
        "AND ($5::text IS NULL OR target_type=$5) AND ($6::text IS NULL OR target_id=$6) "
        "AND ($7::timestamptz IS NULL OR occurred_at >= $7) "
        "AND ($8::timestamptz IS NULL OR occurred_at < $8) "
        "ORDER BY occurred_at DESC,event_id DESC LIMIT $9",
        stamp, last_id, actor_user_id, action, target_type, target_id, start, end, limit + 1,
    )
    return {
        "items": [AuditEvent(**{**row, "changes": json.loads(row["changes"])})
                  for row in rows[:limit]],
        "next_cursor": page_cursor(rows, limit, "occurred_at", "event_id"),
    }
