import asyncio
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.database import BaseDatabase
from scripts import manage_users

SQL_ROOT = Path(__file__).resolve().parents[2] / "database"
_ADMIN = "SELECT user_id,password_hash FROM users WHERE username='admin'"


def test_current_initializer_declares_admin_schema():
    initialization = (SQL_ROOT / "schema_v5.sql").read_text(encoding="utf-8")
    assert "INSERT INTO chat_schema_version VALUES (true, 5)" in initialization
    assert "CREATE TABLE agent_invocations" in initialization
    assert "CREATE TABLE directory_sync_items" in initialization


def test_v4_upgrade_preserves_admin_and_catalog(v4_postgres_target):
    async def scenario():
        dsn, schema = v4_postgres_target
        settings = Settings(_env_file=None, database_url=dsn)
        async with BaseDatabase.maintenance(settings, schema=schema) as db:
            original = await db.fetchrow(_ADMIN)
            await db.execute("UPDATE agents SET name='本地名称' WHERE agent_id='due_diligence'")
            await db.execute("DELETE FROM agents WHERE agent_id='anti_money_laundering'")
            await db.execute("ALTER TABLE runs DROP COLUMN model_id")
        await manage_users.upgrade_admin_v5(settings, schema=schema)
        async with BaseDatabase.maintenance(settings, schema=schema) as db:
            assert await db.fetchval("SELECT version FROM chat_schema_version") == 5
            assert await db.fetchrow(_ADMIN) == original
            assert await db.fetchval(
                "SELECT role_id FROM user_roles WHERE user_id=$1", original[0],
            ) == "system_admin"
            assert await db.fetchval("SELECT count(*) FROM agents WHERE enabled") == 4
            assert await db.fetchval(
                "SELECT name FROM agents WHERE agent_id='due_diligence'",
            ) == "本地名称"
            assert await db.fetchval("SELECT model_id FROM runs LIMIT 1") is None
        with pytest.raises(AppError):
            await manage_users.upgrade_admin_v5(settings, schema=schema)

    asyncio.run(scenario())


def test_v4_upgrade_failure_rolls_back_columns_and_version(v4_postgres_target):
    async def scenario():
        dsn, schema = v4_postgres_target
        settings = Settings(_env_file=None, database_url=dsn)
        async with BaseDatabase.maintenance(settings, schema=schema) as db:
            await db.execute("ALTER TABLE runs DROP COLUMN model_id")
            await db.execute("CREATE TABLE roles (existing text)")
        with pytest.raises(AppError):
            await manage_users.upgrade_admin_v5(settings, schema=schema)
        async with BaseDatabase.maintenance(settings, schema=schema) as db:
            assert await db.fetchval("SELECT version FROM chat_schema_version") == 4
            assert await db.fetchval("SELECT role FROM users WHERE username='admin'") == "admin"
            assert not await db.fetchval(
                """SELECT EXISTS(SELECT FROM information_schema.columns WHERE table_schema=$1 AND
                ((table_name='runs' AND column_name='model_id') OR
                 (table_name='agents' AND column_name='enabled')))""", schema,
            )

    asyncio.run(scenario())
