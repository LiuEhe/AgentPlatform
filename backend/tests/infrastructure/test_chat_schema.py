"""新结构初始化与数据库约束在真实 PostgreSQL 上执行。"""

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.database import BaseDatabase, DatabaseConstraintError


def test_catalog_and_files_have_metadata_only(postgres_target):
    async def scenario():
        dsn, schema = postgres_target
        manager = BaseDatabase.maintenance(
            Settings(_env_file=None, database_url=dsn), schema=schema
        )
        conn = await manager.__aenter__()
        try:
            assert await conn.fetchval("SELECT version FROM chat_schema_version") == 4
            assert set(await conn.fetch("SELECT agent_id FROM agents")) == {
                ("anti_money_laundering",), ("conversation_assistant",), ("due_diligence",),
                ("institution_review",),
            }
            columns = await conn.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema=$1 AND table_name='files'", schema
            )
            assert {r[0] for r in columns} == {
                "file_id", "session_id", "original_name", "source_path", "content_path",
                "size_bytes", "content_chars", "created_at",
            }
            with pytest.raises(DatabaseConstraintError):
                await conn.execute(
                    "INSERT INTO chat_sessions(session_id,agent_id,title,user_id) VALUES($1,"
                    "'unknown','x',(SELECT user_id FROM users LIMIT 1))",
                    uuid4(),
                )
            first, second, run, message, file = [uuid4() for _ in range(5)]
            for session in (first, second):
                await conn.execute(
                    "INSERT INTO chat_sessions(session_id,agent_id,title,user_id) "
                    "VALUES($1,'conversation_assistant','x',(SELECT user_id FROM users LIMIT 1))",
                    session,
                )
            await conn.execute(
                "INSERT INTO runs(run_id,session_id,client_message_id,status) "
                "VALUES($1,$2,'client','queued')", run, first,
            )
            with pytest.raises(DatabaseConstraintError):
                await conn.execute(
                    "INSERT INTO runs(run_id,session_id,client_message_id,status) "
                    "VALUES($1,$2,'client','queued')", uuid4(), first,
                )
            with pytest.raises(DatabaseConstraintError):
                await conn.execute(
                    "INSERT INTO messages(message_id,session_id,run_id,sequence,role,content) "
                    "VALUES($1,$2,$3,1,'user','x')", message, second, run,
                )
            await conn.execute(
                "INSERT INTO messages(message_id,session_id,run_id,sequence,role,content) "
                "VALUES($1,$2,$3,1,'user','x')", message, first, run,
            )
            await conn.execute(
                "INSERT INTO files(file_id,session_id,original_name,source_path,content_path,"
                "size_bytes,content_chars) "
                "VALUES($1,$2,'x.docx','a/source.docx','a/content.md',1,1)",
                file,
                second,
            )
            with pytest.raises(DatabaseConstraintError):
                await conn.execute(
                    "INSERT INTO message_files VALUES($1,$2,$3,0)", first, message, file
                )
        finally:
            await manager.__aexit__(None, None, None)

    asyncio.run(scenario())


@pytest.mark.parametrize("agent_id", ["due_diligence", "anti_money_laundering"])
def test_catalog_seed_preserves_conflicting_row(postgres_target, agent_id):
    script = (Path(__file__).parents[2] / "database" / f"add_{agent_id}_agent.sql").read_text(
        encoding="utf-8",
    )

    async def scenario():
        dsn, schema = postgres_target
        settings = Settings(_env_file=None, database_url=dsn)
        async with BaseDatabase.maintenance(settings, schema=schema) as conn:
            await conn.execute("DELETE FROM agents WHERE agent_id=$1", agent_id)
            await conn.execute(script)
            await conn.execute(script)
            assert await conn.fetchval(
                "SELECT count(*) FROM agents WHERE agent_id=$1", agent_id,
            ) == 1
            await conn.execute("UPDATE agents SET name='冲突' WHERE agent_id=$1", agent_id)
            with pytest.raises(AppError) as error:
                await conn.execute(script)
            assert error.value.code == "STORAGE_UNAVAILABLE"
            await conn.execute("ROLLBACK")
            value = await conn.fetchval("SELECT name FROM agents WHERE agent_id=$1", agent_id)
            assert value == "冲突"
            await conn.execute("DELETE FROM chat_schema_version")
            with pytest.raises(AppError) as version_error:
                await conn.execute(script)
            assert version_error.value.code == "STORAGE_UNAVAILABLE"
            await conn.execute("ROLLBACK")
            assert await conn.fetchval(
                "SELECT name FROM agents WHERE agent_id=$1", agent_id,
            ) == "冲突"

    asyncio.run(scenario())
