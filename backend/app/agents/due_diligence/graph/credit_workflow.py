"""Material recognition and evidence-backed credit review."""

import asyncio
import json
from dataclasses import dataclass
from typing import Annotated, TypedDict

from langgraph.channels import UntrackedValue
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.agents.due_diligence.credit import (
    assess_case,
    extract_evidence,
    field_candidates,
    recognized_evidence,
    scoped_sources,
    validate_review_value,
)
from app.agents.due_diligence.extraction.routing import read_images
from app.agents.due_diligence.extraction.tables import table_evidence
from app.agents.due_diligence.nodes.analysis import analyze
from app.agents.due_diligence.nodes.narrative import enrich
from app.agents.due_diligence.nodes.semantic_extraction import extract_material_fields
from app.nodes.document.parse import DocumentParseError
from app.schemas.conversation_turn import ConversationTurnResources

MAX_IN_FLIGHT_MATERIALS = 10


@dataclass(frozen=True)
class CreditContext:
    resources: ConversationTurnResources
    model: object
    stage: object
    run_id: str
    model_slots: asyncio.Semaphore


class CreditState(TypedDict, total=False):
    input: Annotated[tuple, UntrackedValue(tuple)]
    changed: Annotated[list, UntrackedValue(list)]
    result: Annotated[dict, UntrackedValue(dict)]
    completed_run_id: str | None


async def load(_state, runtime: Runtime[CreditContext]):
    return {"input": await runtime.context.resources.load_diligence()}


async def recognize(state: CreditState, runtime: Runtime[CreditContext]):
    case, materials, requested, _ = state["input"]
    selected = [item for item in materials if item["id"] in requested]
    file_slots = asyncio.Semaphore(MAX_IN_FLIGHT_MATERIALS)

    async def parse(item):
        async with file_slots:
            try:
                context = runtime.context
                type_id = item["type_id"] if item.get("type_manual") else "M99"
                vision = context.model is not None and getattr(
                    context.resources, "diligence_vision", False
                )
                blocks = await context.resources.parse_diligence(
                    {**item, "vision": vision and type_id != "M05"}
                )
                await read_images(blocks, context)
                for block in blocks:
                    block.setdefault("method", "ocr" if block.get("quality") == "ocr" else "local")
                model_entries, model_failed = [], False
                if context.model is not None:
                    async with context.model_slots:
                        type_id, model_entries, model_failed = await extract_material_fields(
                            context.model, type_id, blocks
                        )
                evidence = extract_evidence(
                    item["id"],
                    type_id,
                    blocks,
                    model_entries=model_entries,
                    company_name=case.get("company_name", ""),
                )
                rows = table_evidence(item["id"], type_id, blocks, case.get("company_name", ""))
                if rows:
                    evidence = rows
                complete = any(
                    item.get("field_key") or item.get("detail") for item in evidence
                ) and all(block.get("quality") != "partial" for block in blocks)
                outcome = "complete" if type_id != "M99" and complete else "review"
                error = "DUE_DILIGENCE_EXTRACTION_FAILED" if model_failed and not complete else None
                return {
                    **item,
                    "status": outcome,
                    "error": error,
                    "type_id": type_id,
                    "blocks": blocks,
                    "evidence": evidence,
                }
            except DocumentParseError as error:
                return {
                    **item,
                    "status": "failed",
                    "error": error.code,
                    "blocks": [],
                    "evidence": [],
                }

    total = len(selected)
    if not total:
        return {"changed": []}
    runtime.context.stage(f"已处理 0/{total} 份材料")
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(parse(item)) for item in selected]
        for processed, completed in enumerate(asyncio.as_completed(tasks), 1):
            await completed
            runtime.context.stage(f"已处理 {processed}/{total} 份材料")
    return {"changed": [task.result() for task in tasks]}


async def review(state: CreditState, runtime: Runtime[CreditContext]):
    parsed_count = len(state["changed"])
    progress = f"已处理 {parsed_count}/{parsed_count} 份材料 · " if parsed_count else ""
    runtime.context.stage(progress + "正在核对材料与授信字段")
    case, materials, _, _ = state["input"]
    changed = {item["id"]: item for item in state["changed"]}
    current = [changed.get(item["id"], item) for item in materials]
    evidence = recognized_evidence(current)
    local = field_candidates(
        evidence,
        template_code=case["template_code"],
        company_name=case["company_name"],
    )
    scoped = scoped_sources(evidence, case["company_name"])
    fields = {item["field_key"]: item for item in local}
    old = json.loads(case["result"]).get("fields", {})
    for key, field in old.items():
        if field.get("source") == "manual" and (
            not field["evidence_ids"]
            or (
                key in fields
                and validate_review_value(
                    key,
                    field["value"],
                    field["evidence_ids"],
                    scoped,
                )
            )
        ):
            fields[key] = field
    check = assess_case(case, current, fields)
    return {
        "result": {"fields": fields, "evidence": evidence, **check},
        "completed_run_id": runtime.context.run_id,
    }


async def investigate(state: CreditState, runtime: Runtime[CreditContext]):
    case = state["input"][0]
    runtime.context.stage("正在复算财务指标和经营明细")
    result = await asyncio.to_thread(analyze, case, state["result"], json.loads(case["result"]))
    runtime.context.stage("正在生成调查清单和章节草稿")
    await enrich(result, runtime.context)
    return {"result": result}


def build_credit_workflow(checkpointer):
    graph = StateGraph(CreditState, context_schema=CreditContext)
    graph.add_node(load)
    graph.add_node(recognize)
    graph.add_node(review)
    graph.add_node(investigate)
    graph.add_edge(START, "load")
    graph.add_edge("load", "recognize")
    graph.add_edge("recognize", "review")
    graph.add_edge("review", "investigate")
    graph.add_edge("investigate", END)
    return graph.compile(checkpointer=checkpointer)
