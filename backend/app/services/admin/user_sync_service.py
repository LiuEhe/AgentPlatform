"""手动目录同步，预览和已确认的变更分别落库。"""

import asyncio
import hashlib
import json
import logging
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import Protocol
from uuid import UUID

from app.core.errors import AppError
from app.infrastructure.database import DatabaseConstraintError
from app.infrastructure.identity.audit_store import append_audit
from app.schemas.admin import DirectoryAction, DirectoryApplyRequest, DirectorySnapshot

logger = logging.getLogger(__name__)
_ACTIONS = ("create", "update", "disable", "conflict", "missing")
_PREVIEW_TTL = timedelta(minutes=30)


class DirectorySource(Protocol):
    source_key: str

    async def read_snapshot(self) -> DirectorySnapshot: ...


@dataclass(frozen=True)
class DirectoryChange:
    external_id: str
    action: DirectoryAction
    username: str | None = None
    display_name: str | None = None
    email: str | None = None
    person_status: str | None = None
    user_id: UUID | None = None
    expected_updated_at: datetime | None = None
    candidates: list[dict] = field(default_factory=list)


def compare_directory(snapshot, bindings, candidates):
    usernames, emails = defaultdict(list), defaultdict(list)
    for candidate in candidates:
        usernames[candidate["username"]].append(candidate)
        if candidate["email"]:
            emails[candidate["email"].lower()].append(candidate)
    active = [person for person in snapshot.people if person.status == "active"]
    name_frequency = Counter(person.username for person in active)
    email_frequency = Counter(person.email.lower() for person in active if person.email)

    changes = []
    for person in snapshot.people:
        current = bindings.get(person.external_id)
        fields = {
            "username": person.username, "display_name": person.display_name,
            "email": person.email, "person_status": person.status,
        }
        if current is not None:
            if person.status == "departed":
                action = "disable" if current["status"] == "active" else None
            else:
                changed = (person.display_name, person.email) != (
                    current["display_name"], current["email"],
                )
                action = "update" if changed else None
            if action:
                changes.append(DirectoryChange(
                    person.external_id, action, **fields,
                    user_id=current["user_id"], expected_updated_at=current["updated_at"],
                ))
            continue
        if person.status == "departed":
            continue
        matching = usernames.get(person.username, []) + emails.get((person.email or "").lower(), [])
        by_id = {str(match["user_id"]): match for match in matching}
        choices = [
            {
                "user_id": identifier, "username": match["username"],
                "display_name": match["display_name"],
                "updated_at": match["updated_at"].isoformat(),
            }
            for identifier, match in sorted(by_id.items())
            if not match.get("already_bound", False)
        ]
        collision = (
            by_id or person.username == "admin"
            or name_frequency[person.username] > 1
            or (person.email is not None and email_frequency[person.email.lower()] > 1)
        )
        changes.append(DirectoryChange(
            person.external_id, "conflict" if collision else "create", **fields, candidates=choices,
        ))

    current_ids = {person.external_id for person in snapshot.people}
    for external_id in bindings.keys() - current_ids:
        current = bindings[external_id]
        changes.append(DirectoryChange(
            external_id, "missing", username=current["username"],
            display_name=current["display_name"], user_id=current["user_id"],
        ))
    return changes


def _digest(value):
    serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def _stale():
    return AppError("SYNC_PREVIEW_STALE", "同步预览已变化，请重新生成预览", 409)


def _confirmed_items(rows, confirmation):
    by_id = {str(row["item_id"]): row for row in rows}
    disable = set(confirmation["confirmed_disable_item_ids"])
    bindings = {item["item_id"]: item["user_id"] for item in confirmation["bindings"]}
    if len(disable) != len(confirmation["confirmed_disable_item_ids"]) or (
        len(bindings) != len(confirmation["bindings"])
        or len(set(bindings.values())) != len(bindings)
    ):
        raise AppError("VALIDATION_ERROR", "同步确认含有重复的账号或条目", 422)
    if any(by_id.get(item_id, {}).get("action") != "disable" for item_id in disable):
        raise AppError("VALIDATION_ERROR", "请从预览中选择需要停用的账号", 422)
    for item_id, user_id in bindings.items():
        row = by_id.get(item_id, {})
        if row.get("action") != "conflict" or not any(
            candidate["user_id"] == user_id for candidate in row["candidates"]
        ):
            raise AppError("VALIDATION_ERROR", "请从该冲突条目的候选账号中选择绑定", 422)
    return [
        row for row in rows if row["action"] in {"create", "update"}
        or str(row["item_id"]) in disable or str(row["item_id"]) in bindings
    ], bindings


class UserSyncService:
    def __init__(self, store, identities, passwords, *, source: DirectorySource | None = None):
        self.store = store
        self.identities = identities
        self.passwords = passwords
        self.source = source

    def source_status(self):
        return {
            "configured": self.source is not None,
            "source_key": self.source.source_key if self.source else None,
        }

    async def list_batches(self, limit, cursor):
        return await self.store.list_batches(limit, cursor)

    async def read_batch(self, batch_id):
        return await self.store.batch(batch_id)

    async def list_items(self, batch_id, limit, cursor):
        return await self.store.list_items(batch_id, limit, cursor)

    async def _snapshot(self):
        if self.source is None:
            raise AppError("SYNC_SOURCE_NOT_CONFIGURED", "暂未接入用户目录", 503)
        try:
            async with asyncio.timeout(30):
                snapshot = await self.source.read_snapshot()
            external_ids = {person.external_id for person in snapshot.people}
            if not snapshot.complete or len(external_ids) != len(snapshot.people):
                return None, None, "SYNC_SOURCE_INCOMPLETE"
            data = [person.model_dump(mode="json") for person in sorted(
                snapshot.people, key=lambda record: record.external_id,
            )]
            return snapshot, _digest(data), None
        except Exception as exc:
            logger.warning("读取目录快照失败 | 异常类型=%s", type(exc).__name__)
            return None, None, "SYNC_SOURCE_UNAVAILABLE"

    async def preview(self, actor):
        await self.identities.require_permission(actor, "sync.manage")
        source_key = self.source.source_key if self.source else None
        snapshot, digest, error_code = await self._snapshot()
        async with self.store.transaction(write=True) as tx:
            await self.identities.require_permission_in_transaction(tx, actor, "sync.manage")
            items = []
            if snapshot is not None:
                bindings, candidates = await self.store.compare_inputs(
                    tx, source_key, snapshot.people,
                )
                items = compare_directory(snapshot, bindings, candidates)
            counts = Counter(item.action for item in items)
            return await self.store.create_batch(
                tx, actor=actor, source_key=source_key, digest=digest,
                counts={action: counts[action] for action in _ACTIONS},
                error_code=error_code, items=items,
            )

    @staticmethod
    def _validate_batch(batch, apply_digest):
        if batch["status"] == "applied":
            if batch["apply_digest"] != apply_digest:
                raise AppError("SYNC_ALREADY_APPLIED", "此批次已按其他确认内容应用", 409)
            return False
        if batch["status"] != "preview":
            raise AppError("SYNC_BATCH_NOT_APPLICABLE", "此同步批次无法应用", 409)
        if datetime.now(UTC) - batch["created_at"] > _PREVIEW_TTL:
            raise _stale()
        return True

    async def apply(self, actor, batch_id, payload: DirectoryApplyRequest):
        await self.identities.require_permission(actor, "sync.manage")
        confirmation = payload.model_dump(mode="json")
        confirmation["confirmed_disable_item_ids"].sort()
        confirmation["bindings"].sort(key=lambda row: row["item_id"])
        apply_digest = _digest(confirmation)
        batch = await self.store.batch(batch_id)
        if not self._validate_batch(batch, apply_digest):
            return batch
        if self.source is None or self.source.source_key != batch["source_key"]:
            raise _stale()
        snapshot, digest, _ = await self._snapshot()
        if snapshot is None or digest != batch["snapshot_digest"]:
            latest = await self.store.batch(batch_id)
            if not self._validate_batch(latest, apply_digest):
                return latest
            raise _stale()
        rows = await self.store.batch_items(batch_id)
        selected, bindings = _confirmed_items(rows, confirmation)
        hashes = {
            row["item_id"]: await self.passwords.hash(token_urlsafe(14))
            for row in selected if row["action"] == "create"
        }
        try:
            return await self._apply_transaction(
                actor, batch_id, snapshot, digest, apply_digest, selected, bindings, hashes,
            )
        except DatabaseConstraintError as exc:
            if exc.sqlstate == "23505" and exc.constraint_name in {
                "users_username_key", "directory_identities_pkey",
                "directory_identities_user_id_key",
            }:
                raise _stale() from None
            raise

    async def _apply_transaction(
        self, actor, batch_id, snapshot, digest, apply_digest, selected, requested_bindings, hashes,
    ):
        async with self.store.transaction(write=True) as tx:
            await self.identities.require_permission_in_transaction(tx, actor, "sync.manage")
            batch = await self.store.batch(batch_id, tx=tx, lock=True)
            if not self._validate_batch(batch, apply_digest):
                return batch
            if batch["snapshot_digest"] != digest:
                raise _stale()
            source_key = batch["source_key"]
            bindings, candidates = await self.store.compare_inputs(tx, source_key, snapshot.people)
            current = {
                item.external_id: item for item in compare_directory(snapshot, bindings, candidates)
            }
            target_ids = {UUID(identifier) for identifier in requested_bindings.values()}
            if await self.store.bound_users(tx, target_ids):
                raise _stale()
            counts = Counter()
            for row in selected:
                latest = current.get(row["external_id"])
                if latest is None or (
                    latest.action != row["action"] or latest.user_id != row["user_id"]
                    or latest.expected_updated_at != row["expected_updated_at"]
                    or latest.candidates != row["candidates"]
                ):
                    raise _stale()
                target = requested_bindings.get(str(row["item_id"]))
                user_id = await self._apply_item(tx, actor, source_key, row, target, hashes)
                await self.store.set_item_result(tx, row["item_id"], user_id)
                counts[row["action"]] += 1
                await append_audit(
                    tx, actor, f"directory.{row['action']}", "user", user_id,
                    {"batch_id": str(batch_id), "source_key": source_key},
                )
            await append_audit(tx, actor, "directory.apply", "sync_batch", batch_id, dict(counts))
            return await self.store.mark_applied(tx, batch_id, actor, apply_digest)

    async def _apply_item(self, tx, actor, source_key, row, target, hashes):
        action = row["action"]
        if action == "create":
            created = await self.identities.insert_local_user_in_transaction(
                tx, row["username"], row["display_name"], hashes[row["item_id"]],
                temporary=True, status="disabled",
            )
            user_id = created["user_id"]
        else:
            user_id = UUID(target) if target is not None else row["user_id"]
            expected = row["expected_updated_at"]
            if target is not None:
                candidate = next(item for item in row["candidates"] if item["user_id"] == target)
                expected = datetime.fromisoformat(candidate["updated_at"])
            await self.identities.protect_user_in_transaction(tx, actor, user_id)
            current = await tx.fetchval(
                "SELECT updated_at FROM users WHERE user_id=$1 FOR UPDATE", user_id,
            )
            if current != expected:
                raise _stale()
        if action in {"create", "conflict"}:
            await tx.execute(
                "INSERT INTO directory_identities(source_key,external_id,user_id) VALUES($1,$2,$3)",
                source_key, row["external_id"], user_id,
            )
        if action == "disable":
            await self.identities.set_status_in_transaction(tx, user_id, "disabled")
        else:
            await tx.execute(
                "UPDATE users SET display_name=$2,email=$3,updated_at=clock_timestamp() "
                "WHERE user_id=$1",
                user_id, row["display_name"], row["email"],
            )
        return user_id
