"""新结构初始化与数据库约束在真实 PostgreSQL 上执行。"""

import asyncio
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.infrastructure.database import BaseDatabase, DatabaseConstraintError


def test_catalog_and_files_have_metadata_only(postgres_target):
    async def scenario():
        dsn, schema = postgres_target
        manager = BaseDatabase.maintenance(
            Settings(_env_file=None, database_url=dsn), schema=schema
        )
        conn = await manager.__aenter__()
        try:
            assert await conn.fetchval("SELECT version FROM chat_schema_version") == 7
            tables = await conn.fetch(
                "SELECT table_name FROM information_schema.tables WHERE table_schema=$1", schema
            )
            assert {"agent_invocations", "directory_sync_items", "due_diligence_cases",
                    "due_diligence_materials", "due_diligence_reports", "due_diligence_runs",
                    "due_diligence_details"} <= {row[0] for row in tables}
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
