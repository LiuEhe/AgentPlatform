import asyncio
from pathlib import Path
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.infrastructure.database import BaseDatabase
from scripts.manage_users import upgrade_admin_v5, upgrade_due_diligence_v6


def test_upgrade_archives_old_diligence_and_preserves_existing_workspace_data(v4_postgres_target):
    async def scenario():
        dsn, schema = v4_postgres_target
        settings = Settings(_env_file=None, database_url=dsn)
        await upgrade_admin_v5(settings, schema=schema)
        old, ordinary, run_id, message, file_id = (uuid4() for _ in range(5))
        async with BaseDatabase.maintenance(settings, schema=schema) as db:
            user = await db.fetchval("SELECT user_id FROM users WHERE username='admin'")
            await db.execute(
                """INSERT INTO chat_sessions(session_id,user_id,agent_id,title,last_sequence)
                   VALUES($1,$3,'due_diligence','旧档',1),($2,$3,'conversation_assistant','会话',0)""",
                old,
                ordinary,
                user,
            )
            await db.execute(
                "INSERT INTO runs(run_id,session_id,client_message_id,status,finished_at) "
                "VALUES($1,$2,'old-run','succeeded',now())",
                run_id,
                old,
            )
            await db.execute(
                "INSERT INTO messages(message_id,session_id,run_id,sequence,role,content) "
                "VALUES($1,$2,$3,1,'user','旧内容')",
                message,
                old,
                run_id,
            )
            await db.execute(
                """INSERT INTO files
                   (file_id,session_id,original_name,source_path,content_path,size_bytes,content_chars)
                   VALUES($1,$2,'旧材料.pdf','source.pdf','content.md',16,8)""",
                file_id,
                old,
            )
        await upgrade_due_diligence_v6(settings, schema=schema)
        async with BaseDatabase.maintenance(settings, schema=schema) as db:
            cases = await db.fetch("SELECT session_id,phase,company_name FROM due_diligence_cases")
            assert [tuple(row) for row in cases] == [(old, "archived", "旧档")]
            assert (
                await db.fetchval("SELECT content FROM messages WHERE message_id=$1", message)
                == "旧内容"
            )
            assert (
                await db.fetchval("SELECT original_name FROM files WHERE file_id=$1", file_id)
                == "旧材料.pdf"
            )
            assert (
                await db.fetchval("SELECT title FROM chat_sessions WHERE session_id=$1", ordinary)
                == "会话"
            )
            assert await db.fetchval("SELECT version FROM chat_schema_version") == 6
        with pytest.raises(AppError):
            await upgrade_due_diligence_v6(settings, schema=schema)

    asyncio.run(scenario())


def test_normalize_loan_type_updates_only_working_cases_and_their_create_input(postgres_target):
    async def scenario():
        dsn, schema = postgres_target
        settings = Settings(_env_file=None, database_url=dsn)
        database = Path(__file__).resolve().parents[2] / "database"
        source = database / "normalize_due_diligence_loan_type.sql"
        working, archived = uuid4(), uuid4()
        old = "普惠小微流动资金贷款"
        async with BaseDatabase.maintenance(settings, schema=schema) as db:
            user = await db.fetchval("SELECT user_id FROM users WHERE username='admin'")
            for session_id, phase in [(working, "collecting"), (archived, "archived")]:
                await db.execute(
                    "INSERT INTO chat_sessions(session_id,user_id,agent_id,title) "
                    "VALUES($1,$2,'due_diligence','合成档案')", session_id, user,
                )
                await db.execute(
                    """INSERT INTO due_diligence_cases
                       (session_id,user_id,client_request_id,create_input,company_name,
                        amount_wan,loan_type,template_code,phase)
                       VALUES($1,$2,$1,jsonb_build_object('loan_type', $3::text),
                              '合成档案',100,$3,'puhui',$4)""",
                    session_id, user, old, phase,
                )
            for _ in range(2):
                await db.execute(source.read_text(encoding="utf8"))
            rows = await db.fetch(
                "SELECT session_id, loan_type, create_input->>'loan_type' AS input "
                "FROM due_diligence_cases"
            )
            assert {r["session_id"]: (r["loan_type"], r["input"]) for r in rows} == {
                working: ("流动资金贷款", "流动资金贷款"), archived: (old, old)
            }

    asyncio.run(scenario())
