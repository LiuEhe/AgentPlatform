"""外部身份和同步批次的持久化。"""

import json
from datetime import datetime
from uuid import UUID, uuid4

from app.core.errors import AppError
from app.infrastructure.database import BaseDatabase

_BATCH_FIELDS = "batch_id,source_key,status,counts,created_at,applied_at,error_code"
_USER_FIELDS = "u.user_id,u.username,u.display_name,u.email,u.status,u.updated_at"


def batch_view(row):
    return {**dict(row), "counts": json.loads(row["counts"])}


def item_view(row):
    return {**dict(row), "candidates": json.loads(row["candidates"])}


def _batch_cursor(cursor):
    if cursor is None:
        return None, None
    try:
        stamp, identifier = cursor.split("/", 1)
        moment = datetime.fromisoformat(stamp)
        if moment.tzinfo is None:
            raise ValueError
        return moment, UUID(identifier)
    except ValueError:
        raise AppError("VALIDATION_ERROR", "同步批次分页标识无效", 422) from None


class DirectorySyncStore(BaseDatabase):
    async def compare_inputs(self, tx, source_key, people):
        bindings = await tx.fetch(
            f"SELECT d.external_id,{_USER_FIELDS} FROM directory_identities d "
            "JOIN users u USING(user_id) WHERE d.source_key=$1",
            source_key,
        )
        candidates = await tx.fetch(
            f"SELECT {_USER_FIELDS}, EXISTS("
            "SELECT FROM directory_identities d WHERE d.user_id=u.user_id) AS already_bound "
            "FROM users u "
            "WHERE u.username<>'admin' "
            "AND (u.username=ANY($1::text[]) OR lower(u.email)=ANY($2::text[])) "
            "ORDER BY u.username,u.user_id",
            [person.username for person in people],
            [person.email.lower() for person in people if person.email],
        )
        return {row["external_id"]: row for row in bindings}, candidates

    async def bound_users(self, tx, user_ids):
        return set(row["user_id"] for row in await tx.fetch(
            "SELECT user_id FROM directory_identities WHERE user_id=ANY($1::uuid[])",
            list(user_ids),
        ))

    async def create_batch(self, tx, *, actor, source_key, digest, counts, error_code, items):
        batch_id = uuid4()
        row = await tx.fetchrow(
            f"""INSERT INTO directory_sync_batches
            (batch_id,created_by,source_key,status,snapshot_digest,counts,error_code)
            VALUES($1,$2,$3,$4,$5,$6::jsonb,$7) RETURNING {_BATCH_FIELDS}""",
            batch_id, actor.user.user_id, source_key, "failed" if error_code else "preview",
            digest, json.dumps(counts), error_code,
        )
        for item in items:
            await tx.execute(
                """INSERT INTO directory_sync_items
                (item_id,batch_id,external_id,action,username,display_name,email,person_status,
                 user_id,expected_updated_at,candidates)
                VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb)""",
                uuid4(), batch_id, item.external_id, item.action, item.username, item.display_name,
                item.email, item.person_status, item.user_id, item.expected_updated_at,
                json.dumps(item.candidates, ensure_ascii=False),
            )
        return batch_view(row)

    async def list_batches(self, limit, cursor):
        created_at, batch_id = _batch_cursor(cursor)
        rows = await self.fetch(
            f"""SELECT {_BATCH_FIELDS} FROM directory_sync_batches
            WHERE ($1::timestamptz IS NULL OR (created_at,batch_id)<($1,$2::uuid))
            ORDER BY created_at DESC,batch_id DESC LIMIT $3""",
            created_at, batch_id, limit + 1,
        )
        last = rows[min(len(rows), limit) - 1] if len(rows) > limit else None
        next_cursor = f'{last["created_at"].isoformat()}/{last["batch_id"]}' if last else None
        return {"items": [batch_view(row) for row in rows[:limit]], "next_cursor": next_cursor}

    async def batch(self, batch_id, *, tx=None, lock=False):
        conn = tx if tx is not None else self
        sql = (
            f"SELECT {_BATCH_FIELDS},snapshot_digest,apply_digest "
            "FROM directory_sync_batches WHERE batch_id=$1"
        )
        row = await conn.fetchrow(sql + (" FOR UPDATE" if lock else ""), batch_id)
        if row is None:
            raise AppError("SYNC_BATCH_NOT_FOUND", "同步批次不存在", 404)
        return batch_view(row)

    async def list_items(self, batch_id, limit, cursor):
        try:
            after = UUID(cursor) if cursor else None
        except ValueError:
            raise AppError("VALIDATION_ERROR", "同步明细分页标识无效", 422) from None
        async with self.transaction() as tx:
            await self.batch(batch_id, tx=tx)
            rows = await tx.fetch(
                "SELECT * FROM directory_sync_items WHERE batch_id=$1 "
                "AND ($2::uuid IS NULL OR item_id>$2) ORDER BY item_id LIMIT $3",
                batch_id, after, limit + 1,
            )
        return {
            "items": [item_view(row) for row in rows[:limit]],
            "next_cursor": str(rows[limit - 1]["item_id"]) if len(rows) > limit else None,
        }

    async def batch_items(self, batch_id, *, tx=None):
        return [
            item_view(row) for row in await (tx if tx is not None else self).fetch(
                "SELECT * FROM directory_sync_items WHERE batch_id=$1 ORDER BY external_id",
                batch_id,
            )
        ]

    async def mark_applied(self, tx, batch_id, actor, apply_digest):
        row = await tx.fetchrow(
            f"""UPDATE directory_sync_batches SET status='applied', applied_by=$2,
            applied_at=clock_timestamp(), apply_digest=$3
            WHERE batch_id=$1 RETURNING {_BATCH_FIELDS}""",
            batch_id, actor.user.user_id, apply_digest,
        )
        return batch_view(row)

    async def set_item_result(self, tx, item_id, user_id):
        await tx.execute(
            "UPDATE directory_sync_items SET applied=true,user_id=$2 WHERE item_id=$1",
            item_id, user_id,
        )
