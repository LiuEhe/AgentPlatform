import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.database import Database
from app.infrastructure.identity.directory_sync_store import DirectorySyncStore
from app.infrastructure.identity.passwords import PasswordHasher
from app.infrastructure.identity.postgres_store import IdentityStore
from app.schemas.admin import DirectoryApplyRequest, DirectoryPerson, DirectorySnapshot
from app.services.admin.user_sync_service import UserSyncService, compare_directory


def person(external_id, username, display_name, status="active"):
    return DirectoryPerson(
        external_id=external_id, username=username, display_name=display_name, status=status,
    )


def test_directory_distinguishes_departures_missing_and_unbound_conflicts():
    now = datetime.now(UTC)
    jane, missing = uuid4(), uuid4()
    people = DirectorySnapshot(
        people=[
            person("1", "jane", "Jane", "departed"),
            person("3", "alex", "Alex"),
            person("4", "riley", "Riley"),
        ],
        complete=True,
    )
    bindings = {
        "1": {"user_id": jane, "username": "jane", "display_name": "Jane", "email": None,
              "status": "active", "updated_at": now},
        "2": {"user_id": missing, "username": "pat", "display_name": "Pat", "email": None,
              "status": "active", "updated_at": now},
    }
    existing = [{"user_id": uuid4(), "username": "alex", "display_name": "Alex", "email": None,
                 "status": "active", "updated_at": now}]
    items = compare_directory(people, bindings, existing)
    assert {item.external_id: item.action for item in items} == {
        "1": "disable", "2": "missing", "3": "conflict", "4": "create",
    }
    assert next(item for item in items if item.external_id == "1").user_id == jane


def test_directory_apply_is_atomic_repeatable_and_revokes_departed_user(postgres_target):
    class Source:
        source_key = "acceptance"
        complete = False
        people = [person("1", "jane", "Jane"), person("2", "alex", "Alex")]

        async def read_snapshot(self):
            return DirectorySnapshot(people=self.people, complete=self.complete)

    async def scenario():
        dsn, schema = postgres_target
        database = Database(Settings(_env_file=None, database_url=dsn), schema=schema)
        identities, store = IdentityStore(database), DirectorySyncStore(database)
        passwords = PasswordHasher()
        await database.initialize()
        try:
            actor = await identities.read_context(bytes(32))
            alex = uuid4()
            await store.execute(
                "INSERT INTO users (user_id,username,display_name,password_hash,status,"
                "must_change_password) VALUES($1,'alex','Original','seed','active',false)", alex,
            )
            source = Source()
            app = UserSyncService(store, identities, passwords, source=source)
            empty = DirectoryApplyRequest(confirmed_disable_item_ids=[], bindings=[])
            failed = await app.preview(actor)
            assert failed["status"] == "failed"
            assert failed["error_code"] == "SYNC_SOURCE_INCOMPLETE"
            with pytest.raises(AppError, match="无法应用"):
                await app.apply(actor, failed["batch_id"], empty)

            source.complete = True
            preview = await app.preview(actor)
            rows = await store.batch_items(preview["batch_id"])
            conflict = next(row for row in rows if row["action"] == "conflict")
            confirmation = DirectoryApplyRequest(
                confirmed_disable_item_ids=[],
                bindings=[{"item_id": conflict["item_id"], "user_id": alex}],
            )
            created_a, created_b = await asyncio.gather(
                app.apply(actor, preview["batch_id"], confirmation),
                app.apply(actor, preview["batch_id"], confirmation),
            )
            assert created_a["applied_at"] == created_b["applied_at"]
            assert await store.fetchval("SELECT count(*) FROM directory_identities") == 2
            assert await store.fetchval(
                "SELECT count(*) FROM admin_audit_events WHERE action='directory.apply'",
            ) == 1
            jane = await store.fetchrow(
                "SELECT user_id,status,must_change_password FROM users WHERE username='jane'",
            )
            assert (jane["status"], jane["must_change_password"]) == ("disabled", True)
            assert await store.fetchval(
                "SELECT display_name FROM users WHERE user_id=$1", alex,
            ) == "Alex"
            with pytest.raises(AppError, match="其他确认"):
                await app.apply(actor, preview["batch_id"], empty)

            source.people = [person("2", "alex", "Alex"), person("extra", "alex", "New Alex")]
            already_bound = await app.preview(actor)
            rows = await store.batch_items(already_bound["batch_id"])
            overlap = next(row for row in rows if row["external_id"] == "extra")
            assert overlap["action"] == "conflict"
            assert overlap["candidates"] == []

            await identities.set_status(actor, jane["user_id"], "active")
            await store.execute(
                "INSERT INTO auth_sessions"
                "(auth_session_id,user_id,token_hash,csrf_token,expires_at) "
                "VALUES($1,$2,$3,'sync-csrf',now()+interval '1 day')",
                uuid4(), jane["user_id"], b"j" * 32,
            )
            source.people = [person("1", "renamed", "Jane", "departed")]
            departure = await app.preview(actor)
            rows = await store.batch_items(departure["batch_id"])
            assert {row["action"] for row in rows} == {"disable", "missing"}
            disable = next(row for row in rows if row["action"] == "disable")
            await app.apply(actor, departure["batch_id"], DirectoryApplyRequest(
                confirmed_disable_item_ids=[disable["item_id"]], bindings=[],
            ))
            assert await store.fetchval(
                "SELECT revoked_at IS NOT NULL FROM auth_sessions WHERE token_hash=$1", b"j" * 32,
            )
            assert await store.fetchval(
                "SELECT status FROM users WHERE user_id=$1", alex,
            ) == "active"

            source.people = [person("3", "taylor", "Taylor")]
            pending = await app.preview(actor)
            source.people = [person("3", "taylor", "Updated Taylor")]
            with pytest.raises(AppError, match="重新生成"):
                await app.apply(actor, pending["batch_id"], empty)
            pending = await app.preview(actor)
            await store.execute(
                "CREATE FUNCTION reject_sync_audit() RETURNS trigger AS $$ "
                "BEGIN RAISE EXCEPTION 'test'; END; $$ LANGUAGE plpgsql; "
                "CREATE TRIGGER reject_sync_audit BEFORE INSERT ON admin_audit_events "
                "FOR EACH ROW EXECUTE FUNCTION reject_sync_audit()",
            )
            with pytest.raises(AppError):
                await app.apply(actor, pending["batch_id"], empty)
            assert not await store.fetchval(
                "SELECT EXISTS(SELECT FROM users WHERE username='taylor')",
            )
            assert (await store.batch(pending["batch_id"]))["status"] == "preview"
        finally:
            await passwords.aclose()
            await database.aclose()

    asyncio.run(scenario())
