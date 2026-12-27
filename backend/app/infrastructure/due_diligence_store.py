"""PostgreSQL records for the credit due diligence workbench."""

import json
from collections import Counter
from collections.abc import Awaitable, Callable
from decimal import Decimal
from uuid import UUID, uuid4

from app.core.errors import AppError
from app.schemas.due_diligence import AGENT_ID, MAX_CASE_BYTES, MAX_MATERIALS


def require_result_format(row):
    result = json_value(row, "result")
    if result and result.get("format_version") != 2:
        raise AppError(
            "DUE_DILIGENCE_MIGRATION_REQUIRED",
            "该案件需先迁移原有草稿与财务证据，已保留原始内容。",
            409,
        )


def require_current(case, revision):
    if case["active_run_id"] is not None:
        raise AppError("CONVERSATION_BUSY", "请等待当前批次结束", 409)
    if revision is not None and revision != case["revision"]:
        raise AppError("DUE_DILIGENCE_STALE", "案件已更新，请重新读取后提交", 409)


def json_value(row, key):
    return json.loads(row[key])


def unavailable():
    return AppError("CONVERSATION_NOT_FOUND", "尽调记录不存在", 404)


def material_view(row, *, include_extraction=False):
    view = {
        key: row[key]
        for key in (
            "file_name",
            "size_bytes",
            "sha256",
            "suffix",
            "type_id",
            "type_manual",
            "included",
            "status",
            "error",
            "created_at",
        )
    }
    view.update(
        id=str(row["id"]),
        replaces_material_id=(
            str(row["replaces_material_id"]) if row["replaces_material_id"] else None
        ),
    )
    blocks = json_value(row, "blocks")
    if row["status"] in {"complete", "review"}:
        view["methods"] = dict(Counter(b.get("method", "local") for b in blocks))
        view["unreadable"] = sum(b.get("quality") == "partial" for b in blocks)
        view["extracted"] = len(json_value(row, "evidence"))
    if include_extraction:
        view.update(blocks=blocks, evidence=json_value(row, "evidence"))
    return view


class DueDiligenceStore:
    """Shares the platform session lock with runs, deletion and authorization."""

    def __init__(self, conversations):
        self.conversations = conversations

    async def _case(self, conn, actor, case_id: UUID, *, write=False):
        await self.conversations._session(
            conn,
            actor,
            str(case_id),
            lock=write,
            agent_id=AGENT_ID,
        )
        row = await conn.fetchrow("SELECT * FROM due_diligence_cases WHERE session_id=$1", case_id)
        if row is None:
            raise unavailable()
        require_result_format(row)
        result = json_value(row, "result")
        if (
            result
            and "credit_decisions" not in result
            and await conn.fetchval(
                """SELECT EXISTS(SELECT FROM due_diligence_materials
               WHERE session_id=$1 AND type_id IN ('M21','M32')
                 AND (jsonb_array_length(evidence)>0 OR status IN ('review','complete')))""",
                case_id,
            )
        ):
            raise AppError(
                "DUE_DILIGENCE_MIGRATION_REQUIRED",
                "旧征信材料和人工草稿需先核实迁移，原始内容已保留。",
                409,
            )
        return row

    @staticmethod
    async def _material(conn, case_id, material_id):
        row = await conn.fetchrow(
            "SELECT * FROM due_diligence_materials WHERE session_id=$1 AND id=$2",
            case_id,
            material_id,
        )
        if row is None:
            raise unavailable()
        return row

    async def _view(self, conn, row, *, details=True, review_result=None):
        case_id = row["session_id"]
        result = json_value(row, "result") if details else {}
        has_assessment = "issues" in result
        files = []

        evidence = []
        if details:
            files = await conn.fetch(
                "SELECT *, jsonb_array_length(blocks) > 0 AS has_recognized_text "
                "FROM due_diligence_materials WHERE session_id=$1 ORDER BY created_at,id",
                case_id,
            )
            if review_result is not None:
                materials = [material_view(item, include_extraction=True) for item in files]
                result = review_result(row, materials, result)
                evidence = result["evidence"]
            else:
                evidence = [{**item, "reviewable": False} for item in result.get("evidence", [])]
        view = {
            "id": str(case_id),
            "phase": row["phase"],
            "revision": row["revision"],
            "company_name": row["company_name"],
            "amount_wan": str(row["amount_wan"] or ""),
            "loan_type": row["loan_type"],
            "customer_manager": row["customer_manager"],
            "active_run_id": str(row["active_run_id"]) if row["active_run_id"] else None,
            "materials": [
                {**material_view(item), "has_recognized_text": item["has_recognized_text"]}
                for item in files
            ],
            "overrides": {**result.get("overrides", {}), **result.get("scope_overrides", {})},
            "modules": {
                k: v
                for k, v in result.get("modules", {}).items()
                if review_result is not None or k != "credit_report"
            },
            "fields": result.get("fields", {}),
            "evidence": [
                item
                for item in evidence
                if item.get("type_id") not in {"M21", "M32"}
                and not item.get("detail")
                and not item.get("tax")
                and not item.get("contract")
            ],
            "analysis": result.get("analysis", {}),
            "issues": result.get("issues", []),
            "has_assessment": has_assessment,
        }
        return view

    async def list(self, actor, *, limit, cursor):
        page = await self.conversations.list(actor, AGENT_ID, limit=limit, cursor=cursor)
        async with self.conversations.transaction() as conn:
            await self.conversations._principal(conn, actor)
            rows = await conn.fetch(
                "SELECT * FROM due_diligence_cases WHERE user_id=$1 AND session_id=ANY($2::uuid[])",
                actor.user.user_id,
                [UUID(item.session_id) for item in page.items],
            )
            by_id = {str(row["session_id"]): row for row in rows}
            return {
                "cases": [
                    await self._view(conn, by_id[item.session_id], details=False)
                    for item in page.items
                    if item.session_id in by_id
                ],
                "next_cursor": page.next_cursor,
            }

    async def create(self, actor, payload):
        data = payload.model_dump(mode="json")
        async with self.conversations.transaction(write=True) as conn:
            uid = await self.conversations._principal(conn, actor, write=True)
            # Serialize idempotent case creation even when requests arrive through different logins.
            await conn.fetchval(
                "SELECT pg_advisory_xact_lock(hashtextextended($1, 681754))", str(uid)
            )
            row = await conn.fetchrow(
                "SELECT * FROM due_diligence_cases WHERE user_id=$1 AND client_request_id=$2",
                uid,
                payload.client_request_id,
            )
            if row:
                if data != json_value(row, "create_input"):
                    raise AppError("MESSAGE_CONFLICT", "请求标识已用于其他案件内容", 409)
                return await self._view(conn, row)
            case_id = uuid4()
            await conn.execute(
                "INSERT INTO chat_sessions (session_id,user_id,agent_id,title) "
                "VALUES ($1,$2,$3,$4)",
                case_id,
                uid,
                AGENT_ID,
                payload.company_name[:24],
            )
            amount = Decimal(payload.amount_wan)
            row = await conn.fetchrow(
                """INSERT INTO due_diligence_cases
                   (session_id,user_id,client_request_id,create_input,company_name,amount_wan,loan_type,customer_manager)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,$8) RETURNING *""",
                case_id,
                uid,
                payload.client_request_id,
                json.dumps(data),
                payload.company_name,
                amount,
                payload.loan_type,
                payload.customer_manager,
            )
            return await self._view(conn, row)

    async def read(self, actor, case_id, review_result):
        async with self.conversations.transaction() as conn:
            return await self._view(
                conn,
                await self._case(conn, actor, case_id),
                review_result=review_result,
            )

    async def transaction_page(self, actor, case_id, query, collect):
        """Only query a published ledger at the same revision as its case."""
        async with self.conversations.transaction() as conn:
            case = await self._case(conn, actor, case_id)
            require_current(case, query.revision)
            result = json_value(case, "result")
            if result.get("details_revision") != query.revision:
                # Removal, reclassification and applicant changes invalidate the snapshot.
                files = await conn.fetch(
                    """SELECT * FROM due_diligence_materials WHERE session_id=$1 AND included
                       AND type_id IN ('M11','M01','M16','M18','M69') ORDER BY created_at,id""",
                    case_id,
                )
                return collect(
                    case, [material_view(m, include_extraction=True) for m in files], result
                )
            accounts = result["modules"]["bank_flow"]["accounts"]
            if query.account_id and not any(a["id"] == query.account_id for a in accounts):
                raise AppError("INVALID_CONVERSATION_INPUT", "请选择当前案件的账户", 422)
            page = await conn.fetchrow(
                """WITH matches AS (
                    SELECT ordinal,detail FROM due_diligence_details
                    WHERE session_id=$1 AND kind='transactions'
                    AND ($2::text IS NULL OR detail->>'account_id'=$2)
                    AND ($3::text IS NULL OR detail->>'review_state'=$3)
                    AND ($4::text IS NULL OR detail->>'date'>=$4)
                    AND ($5::text IS NULL OR detail->>'date'<=$5)
                    AND ($6::numeric IS NULL OR abs((detail->>'amount')::numeric)>=$6)
                    AND ($7::numeric IS NULL OR abs((detail->>'amount')::numeric)<=$7)
                    AND ($8::boolean IS NULL OR ((detail->>'amount')::numeric>0)=$8)
                    AND ($9::text='' OR strpos(lower(detail->>'memo'),lower($9))>0
                       OR strpos(lower(detail->>'other'),lower($9))>0
                       OR strpos(lower(detail->>'number'),lower($9))>0
                       OR strpos(detail->>'id',lower($9))>0)
                )
                SELECT revision,(SELECT count(*) FROM matches) AS total,
                  (SELECT jsonb_agg(p.detail ORDER BY p.ordinal) FROM
                    (SELECT * FROM matches ORDER BY ordinal LIMIT $10 OFFSET $11) AS p) AS items
                FROM due_diligence_cases WHERE session_id=$1""",
                case_id,
                query.account_id,
                query.state,
                query.start.isoformat() if query.start else None,
                query.end.isoformat() if query.end else None,
                query.minimum,
                query.maximum,
                query.direction == "income" if query.direction else None,
                query.search,
                query.size,
                (query.page - 1) * query.size,
            )
            if not page or page["revision"] != query.revision:
                raise AppError("DUE_DILIGENCE_STALE", "案件已更新，请刷新明细", 409)
            return dict(
                revision=query.revision,
                total=page["total"],
                page=query.page,
                size=query.size,
                items=json.loads(page["items"] or "[]"),
            )

    async def update(self, actor, case_id, payload):
        async with self.conversations.transaction(write=True) as conn:
            case = await self._case(conn, actor, case_id, write=True)
            require_current(case, payload.revision)
            amount = Decimal(payload.amount_wan)
            row = await conn.fetchrow(
                """UPDATE due_diligence_cases
                   SET company_name=$2, amount_wan=$3, loan_type=$4, customer_manager=$5,
                   revision=revision+1, phase='collecting', result=$6
                   WHERE session_id=$1 RETURNING *""",
                case_id,
                payload.company_name,
                amount,
                payload.loan_type,
                payload.customer_manager,
                case["result"],
            )
            await conn.execute(
                "UPDATE chat_sessions SET title=$2,updated_at=clock_timestamp() "
                "WHERE session_id=$1",
                case_id,
                payload.company_name[:24],
            )
            return await self._view(conn, row)

    async def _material_changed(self, conn, case_id, case):
        await conn.execute(
            """UPDATE due_diligence_cases SET revision=revision+1, phase='collecting', result=$2
               WHERE session_id=$1""",
            case_id,
            case["result"],
        )
        await conn.execute(
            "UPDATE chat_sessions SET updated_at=clock_timestamp() WHERE session_id=$1", case_id
        )

    async def add_material(self, actor, case_id, record, publish: Callable[[], Awaitable[None]]):
        async with self.conversations.transaction(write=True) as conn:
            case = await self._case(conn, actor, case_id, write=True)
            duplicate = await conn.fetchrow(
                "SELECT * FROM due_diligence_materials WHERE session_id=$1 AND sha256=$2",
                case_id,
                record["sha256"],
            )
            if duplicate and duplicate["included"]:
                return material_view(duplicate), False
            require_current(case, None)
            replaces = record.get("replaces_material_id")
            if replaces is not None:
                await self._material(conn, case_id, replaces)
                if duplicate and duplicate["id"] == replaces:
                    raise unavailable()
            if duplicate:
                # Reuse the original without charging for duplicate bytes.
                row = await conn.fetchrow(
                    """UPDATE due_diligence_materials
                       SET included=true, status='pending', error=NULL,
                           type_id=$3, type_manual=($3::text IS NOT NULL)
                       WHERE session_id=$1 AND id=$2 RETURNING *""",
                    case_id,
                    duplicate["id"],
                    record.get("type_id"),
                )
            else:
                totals = await conn.fetchrow(
                    "SELECT count(*) AS items,coalesce(sum(size_bytes),0) AS total "
                    "FROM due_diligence_materials WHERE session_id=$1",
                    case_id,
                )
                if (
                    totals["items"] >= MAX_MATERIALS
                    or totals["total"] + record["size_bytes"] > MAX_CASE_BYTES
                ):
                    raise AppError("UPLOAD_TOO_LARGE", "案件材料已达到容量上限", 413)
                row = await conn.fetchrow(
                    """INSERT INTO due_diligence_materials
                       (session_id,id,file_name,suffix,size_bytes,sha256,type_id,replaces_material_id,type_manual)
                       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$7::text IS NOT NULL) RETURNING *""",
                    case_id,
                    record["id"],
                    record["file_name"],
                    record["suffix"],
                    record["size_bytes"],
                    record["sha256"],
                    record.get("type_id"),
                    replaces,
                )
            if replaces is not None:
                await conn.execute(
                    "UPDATE due_diligence_materials SET included=false "
                    "WHERE session_id=$1 AND id=$2",
                    case_id,
                    replaces,
                )
            await self._material_changed(conn, case_id, case)
            if not duplicate:
                await publish()
            return material_view(row), duplicate is None

    async def change_material(self, actor, case_id, material_id, payload):
        async with self.conversations.transaction(write=True) as conn:
            case = await self._case(conn, actor, case_id, write=True)
            require_current(case, payload.revision)
            current = await self._material(conn, case_id, material_id)
            change_type = "type_id" in payload.model_fields_set
            row = await conn.fetchrow(
                """UPDATE due_diligence_materials SET type_id=$3,included=$4,
                   type_manual=CASE WHEN $5 THEN $3::text IS NOT NULL ELSE type_manual END,
                   status=CASE WHEN $5 THEN 'pending' ELSE status END,
                   error=CASE WHEN $5 THEN NULL ELSE error END
                   WHERE session_id=$1 AND id=$2 RETURNING *""",
                case_id,
                material_id,
                payload.type_id if change_type else current["type_id"],
                current["included"] if payload.included is None else payload.included,
                change_type,
            )
            await self._material_changed(conn, case_id, case)
            return material_view(row)

    async def material(self, actor, case_id, material_id):
        async with self.conversations.transaction() as conn:
            await self._case(conn, actor, case_id)
            return await self._material(conn, case_id, material_id)

    @staticmethod
    async def _store_analysis(conn, case_id, result):
        # Tax facts already live on their materials. Only retain the derived summary.
        if "cross_validation" in result.get("modules", {}):
            # Authorization and source visibility may change between reads.
            modules = dict(result["modules"])
            for name in ("basic_diligence", "cross_validation"):
                modules[name] = {
                    k: v for k, v in modules[name].items() if k in ("evaluation", "version")
                }
            result = {**result, "modules": modules}
        if "tax" in result.get("modules", {}):
            tax = {
                key: result["modules"]["tax"][key]
                for key in ("base_year", "signature", "stale", "text", "model_error")
            }
            result = {**result, "modules": {**result["modules"], "tax": tax}}
        if "credit_report" in result.get("modules", {}):
            # Recompute projections on every read, including time-sensitive authorization.
            credit = {
                "subjects": [
                    dict(basis_version=s["basis_version"], evaluation=s["evaluation"])
                    for s in result["modules"]["credit_report"]["subjects"]
                    if s.get("evaluation")
                ]
            }
            result = {**result, "modules": {**result["modules"], "credit_report": credit}}
        if "details" not in result:
            return result
        await conn.execute("DELETE FROM due_diligence_details WHERE session_id=$1", case_id)
        for kind, rows in result["details"].items():
            for offset in range(0, len(rows), 500):
                await conn.execute(
                    """INSERT INTO due_diligence_details(session_id,kind,ordinal,detail)
                    SELECT $1,$2,($3::integer+n-1)::integer,value
                    FROM jsonb_array_elements($4::jsonb) WITH ORDINALITY AS t(value,n)""",
                    case_id,
                    kind,
                    offset,
                    json.dumps(rows[offset : offset + 500]),
                )
        return {
            k: v
            for k, v in result.items()
            if k
            not in {
                "details",
                "evidence",
                "scope_overrides",
                "business_review",
                "credit_detail",
                "basic_details",
                "validation_items",
            }
        }

    async def save_draft(self, actor, case_id, payload, apply_edits, review_result):
        async with self.conversations.transaction(write=True) as conn:
            case = await self._case(conn, actor, case_id, write=True)
            require_current(case, payload.revision)
            rows = await conn.fetch(
                "SELECT * FROM due_diligence_materials WHERE session_id=$1 ORDER BY created_at,id",
                case_id,
            )
            result = apply_edits(
                case,
                json_value(case, "result"),
                [material_view(item, include_extraction=True) for item in rows],
                payload,
            )
            result = await self._store_analysis(conn, case_id, result)
            row = await conn.fetchrow(
                """UPDATE due_diligence_cases SET result=$2::jsonb ||
                   jsonb_build_object('details_revision',revision+1),revision=revision+1
                   WHERE session_id=$1 RETURNING *""",
                case_id,
                json.dumps(result),
            )
            await conn.execute(
                "UPDATE chat_sessions SET updated_at=clock_timestamp() WHERE session_id=$1", case_id
            )
            return await self._view(conn, row, review_result=review_result)

    async def begin_run(self, conn, case_id, request):
        case = await conn.fetchrow("SELECT * FROM due_diligence_cases WHERE session_id=$1", case_id)
        if not case:
            raise unavailable()
        require_result_format(case)
        require_current(case, request.revision)
        available = await conn.fetch(
            "SELECT id,status FROM due_diligence_materials "
            "WHERE session_id=$1 AND included ORDER BY created_at,id",
            case_id,
        )
        known = {row["id"] for row in available}
        requested = set(request.material_ids)
        if request.action == "retry":
            if not requested or len(requested) != len(request.material_ids):
                raise AppError("INVALID_CONVERSATION_INPUT", "请选择要重新识别的材料", 422)
            if not requested <= known:
                raise unavailable()
            chosen = [row["id"] for row in available if row["id"] in requested]
        else:
            if requested:
                raise AppError("INVALID_CONVERSATION_INPUT", "仅重试可指定单项材料", 422)
            chosen = [row["id"] for row in available]
        if request.action == "analyze":
            chosen = []
        elif not available:
            raise AppError("DUE_DILIGENCE_NOT_READY", "请先上传材料", 409)
        return case, chosen

    @staticmethod
    async def bind_run(conn, case, chosen, run_id, request):
        await conn.execute(
            """INSERT INTO due_diligence_runs
               (run_id,session_id,revision,previous_phase,request,material_ids)
               VALUES ($1,$2,$3,$4,$5,$6)""",
            run_id,
            case["session_id"],
            case["revision"],
            case["phase"],
            request.model_dump_json(),
            chosen,
        )
        await conn.execute(
            "UPDATE due_diligence_cases SET phase='processing',active_run_id=$2 "
            "WHERE session_id=$1",
            case["session_id"],
            run_id,
        )

    async def load_run_input(self, owner, case_id, run_id):
        async with self.conversations.transaction() as conn:
            case = await self._case(conn, owner, case_id)
            run = await conn.fetchrow(
                "SELECT * FROM due_diligence_runs WHERE session_id=$1 AND run_id=$2",
                case_id,
                run_id,
            )
            if (
                run is None
                or case["active_run_id"] != run_id
                or case["revision"] != run["revision"]
            ):
                raise AppError("DUE_DILIGENCE_STALE", "运行与案件材料版本不一致", 409)
            rows = await conn.fetch(
                "SELECT * FROM due_diligence_materials WHERE session_id=$1 ORDER BY created_at,id",
                case_id,
            )
            return (
                dict(case),
                [material_view(row, include_extraction=True) for row in rows],
                {str(value) for value in run["material_ids"]},
                json_value(run, "request")["action"],
            )

    @staticmethod
    async def finish_run(conn, case_id, run_id, status, outcome):
        if status == "succeeded":
            summary = await DueDiligenceStore._store_analysis(conn, case_id, outcome["result"])
            updated = await conn.fetchval(
                """UPDATE due_diligence_cases c
                   SET phase='review',active_run_id=NULL,revision=c.revision+1,
                   result=$3::jsonb || jsonb_build_object('details_revision',c.revision+1)
                   FROM due_diligence_runs r WHERE c.session_id=$1 AND c.active_run_id=$2
                   AND r.run_id=$2 AND r.revision=c.revision RETURNING c.revision""",
                case_id,
                run_id,
                json.dumps(summary),
            )
            if updated is None:
                raise AppError("DUE_DILIGENCE_STALE", "运行结果对应的材料版本已改变", 409)
            for item in outcome["materials"]:
                await conn.execute(
                    """UPDATE due_diligence_materials SET status=$3,error=$4,type_id=$5,
                       blocks=$6,evidence=$7 WHERE session_id=$1 AND id=$2""",
                    case_id,
                    UUID(item["id"]),
                    item["status"],
                    item.get("error"),
                    item.get("type_id"),
                    json.dumps(item.get("blocks", [])),
                    json.dumps(item.get("evidence", [])),
                )
            return
        await conn.execute(
            """UPDATE due_diligence_cases c SET phase=r.previous_phase,active_run_id=NULL
               FROM due_diligence_runs r
               WHERE c.session_id=$1 AND c.active_run_id=$2 AND r.run_id=$2""",
            case_id,
            run_id,
        )
