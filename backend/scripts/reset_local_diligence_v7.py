"""Offline local v7 reset. Always back up and rehearse in a new database before applying."""

import argparse
import asyncio
import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit
from uuid import uuid4

import asyncpg
from pydantic import SecretStr

from app.core.config import get_settings
from app.infrastructure.conversation.checkpoints import CheckpointResources, event_loop_factory
from app.infrastructure.database import BaseDatabase
from app.infrastructure.documents.local_file_store import LocalFileStore
from app.schemas.conversation_turn import conversation_thread_id

ROOT = Path(__file__).resolve().parents[1]
AGENT = "due_diligence"
TABLES = (
    "due_diligence_reports",
    "due_diligence_details",
    "due_diligence_runs",
    "due_diligence_materials",
    "due_diligence_cases",
)


def require(condition):
    if not condition:
        raise RuntimeError("Maintenance precondition or verification failed")


def inventory(root):
    require(not root.is_symlink() and not root.is_junction())
    result = {}
    for p in root.rglob("*"):
        require(not p.is_symlink() and not p.is_junction())
        if p.is_file():
            with p.open("rb") as f:
                result[p.relative_to(root)] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


async def sessions(c):
    return await c.fetch(
        "SELECT session_id,user_id FROM chat_sessions WHERE agent_id=$1 ORDER BY session_id", AGENT
    )


async def other(c):
    return await c.fetch(
        """SELECT s.session_id, s.user_id, s.agent_id,
        (SELECT count(*) FROM messages m WHERE m.session_id=s.session_id) msgs,
        (SELECT count(*) FROM files f WHERE f.session_id=s.session_id) files,
        (SELECT count(*) FROM runs r WHERE r.session_id=s.session_id) runs
        FROM chat_sessions s WHERE agent_id<>$1 ORDER BY session_id""",
        AGENT,
    )


async def check(c, files):
    require(await c.fetchval("SELECT version FROM chat_schema_version") == 7)
    require(not await c.fetchval("SELECT count(*) FROM runs WHERE status IN ('queued','running')"))
    targets = await sessions(c)
    ids = {str(row["session_id"]) for row in targets}
    require(all(p.name in ids for p in (files.root / AGENT).glob("*")))
    for sid in ids:
        files.validate_session_deletion(AGENT, sid)
        require(not files.read_deletion_intent(sid))
    return targets, await other(c)


async def reset(c, settings, files, expected):
    require(await check(c, files) == expected)
    targets, untouched = expected
    before = inventory(files.root)
    ids = [t["session_id"] for t in targets]
    for t in targets:
        files.write_deletion_intent(AGENT, str(t["session_id"]), str(t["user_id"]))
    sql = (ROOT / "database/schema_v8.sql").read_text("utf-8")
    async with c.transaction(write=True) as tx:
        await tx.execute("LOCK TABLE chat_sessions IN ACCESS EXCLUSIVE MODE")
        require(await sessions(tx) == targets)
        await tx.execute(
            """DELETE FROM agent_calls WHERE message_id IN
             (SELECT message_id FROM messages WHERE session_id=ANY($1::uuid[]))""",
            ids,
        )
        for table in ("agent_invocations", "message_files", "messages", "files", "runs"):
            await tx.execute(f"DELETE FROM {table} WHERE session_id=ANY($1::uuid[])", ids)
        await tx.execute(
            "DELETE FROM chat_sessions WHERE agent_id=$1 AND session_id=ANY($2::uuid[])", AGENT, ids
        )
        for table in TABLES:
            require(not await tx.fetchval(f"SELECT count(*) FROM {table}"))
        await tx.execute("SET CONSTRAINTS ALL IMMEDIATE")
        await tx.execute("DROP TABLE " + ",".join(TABLES))
        await tx.execute(sql[sql.index("CREATE TABLE due_diligence_cases") :])
        await tx.execute("""
          ALTER TABLE chat_schema_version DROP CONSTRAINT chat_schema_version_version_check;
          UPDATE chat_schema_version SET version=8;
          ALTER TABLE chat_schema_version ADD CHECK (version=8);""")
        await tx.execute(
            "UPDATE agents SET description=$1 WHERE agent_id=$2 AND description=$3",
            "上传材料，复核授信尽调草稿并下载流动资金贷款调查报告。",
            AGENT,
            "通过会话核对公开或合成资料，生成带证据定位的尽调初筛底稿。",
        )
        require(await other(tx) == untouched)
    require(
        not await sessions(c) and await c.fetchval("SELECT version FROM chat_schema_version") == 8
    )
    checkpoints = CheckpointResources(settings)
    try:
        await checkpoints.open()
        await checkpoints.assert_ready()
        for sid in map(str, ids):
            thread = conversation_thread_id(AGENT, sid)
            await checkpoints.delete_thread(thread)
            for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
                require(
                    not await c.fetchval(f"SELECT count(*) FROM {table} WHERE thread_id=$1", thread)
                )
            files.discard_session(AGENT, sid)
            files.discard_deletion_intent(sid)
    finally:
        await checkpoints.aclose()
    require(inventory(files.root) == {k: v for k, v in before.items() if k.parts[0] != AGENT})
    print("Verified v8. Removed", len(ids), "cases. Preserved", len(untouched), "other sessions.")


async def run(apply, bin_dir):
    settings = get_settings()
    url = urlsplit(settings.database_url.get_secret_value())
    require(
        url.hostname in ("127.0.0.1", "localhost")
        and url.path == "/agent_platform"
        and not url.query
    )
    env = {
        **os.environ,
        "PGHOST": url.hostname,
        "PGPORT": str(url.port or 5432),
        "PGUSER": unquote(url.username),
        "PGPASSWORD": unquote(url.password or ""),
    }
    name = "dd_rehearsal_" + uuid4().hex
    backup = ROOT / "data" / ("backup-v7-" + uuid4().hex)
    backup.mkdir()
    dump = backup / "database.dump"
    files = LocalFileStore()
    async with BaseDatabase.maintenance(settings) as live:
        require(await live.fetchval("SELECT current_database()") == "agent_platform")
        require(
            not await live.fetchval("""SELECT count(*) FROM pg_stat_activity
            WHERE datname=current_database() AND pid<>pg_backend_pid()
            AND NOT (state='idle' AND application_name LIKE 'pgAdmin 4%')""")
        )
        expected = await check(live, files)
        subprocess.run(
            [bin_dir / "pg_dump", "-Fc", "-f", dump, "agent_platform"], env=env, check=True
        )
        for path in (files.root, ROOT / "avatars"):
            if path.exists():
                hashes = inventory(path)
                shutil.copytree(path, backup / path.name)
                require(inventory(backup / path.name) == hashes)
        print("Backup verified", backup)
        admin = await asyncpg.connect(url.geturl())
        try:
            await admin.execute(f"CREATE DATABASE {name} TEMPLATE template0")
            try:
                subprocess.run(
                    [bin_dir / "pg_restore", "--exit-on-error", "-d", name, dump],
                    env=env,
                    check=True,
                )
                trial = settings.model_copy(
                    update={"database_url": SecretStr(url._replace(path="/" + name).geturl())}
                )
                async with BaseDatabase.maintenance(trial) as db:
                    require(await db.fetchval("SELECT current_database()") == name)
                    import tempfile

                    with tempfile.TemporaryDirectory(dir=backup) as folder:
                        shutil.copytree(backup / "documents", folder, dirs_exist_ok=True)
                        await reset(db, trial, LocalFileStore(Path(folder)), expected)
            finally:
                await admin.execute(f"DROP DATABASE {name}")
        finally:
            await admin.close()
        if apply:
            require(inventory(files.root) == inventory(backup / "documents"))
            await reset(live, settings, files, expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--pg-bin", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(run(args.apply, args.pg_bin), loop_factory=event_loop_factory)
