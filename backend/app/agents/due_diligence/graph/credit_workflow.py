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
    classify_material,
    extract_evidence,
    field_candidates,
    scoped_sources,
    validate_review_value,
)
from app.agents.due_diligence.nodes.disclosure import suggest_fields
from app.nodes.document.parse import DocumentParseError
from app.schemas.conversation_turn import ConversationTurnResources


@dataclass(frozen=True)
class CreditContext:
    resources: ConversationTurnResources
    model: object
    stage: object
    run_id: str


class CreditState(TypedDict, total=False):
    input: Annotated[tuple, UntrackedValue(tuple)]
    changed: Annotated[list, UntrackedValue(list)]
    result: Annotated[dict, UntrackedValue(dict)]
    completed_run_id: str | None


async def load(_state, runtime: Runtime[CreditContext]):
    return {"input": await runtime.context.resources.load_diligence()}


async def recognize(state: CreditState, runtime: Runtime[CreditContext]):
    _, materials, requested, _ = state["input"]
    selected = [item for item in materials if item["id"] in requested]
    changed = []
    semaphore = asyncio.Semaphore(2)

    async def parse(item):
        async with semaphore:
            try:
                blocks = await runtime.context.resources.parse_diligence(item)
                type_id = item["type_id"] or classify_material(blocks, item["file_name"])
                evidence = extract_evidence(item["id"], type_id, blocks)
                complete = any(item.get("field_key") for item in evidence) and all(
                    block.get("quality") != "partial" for block in blocks
                )
                outcome = "complete" if type_id != "M99" and complete else "review"
                return {
                    **item,
                    "status": outcome,
                    "error": None,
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

    for start in range(0, len(selected), 8):
        runtime.context.stage(f"已处理 {len(changed)}/{len(selected)} 份材料")
        async with asyncio.TaskGroup() as group:
            batch = [group.create_task(parse(item)) for item in selected[start : start + 8]]
        changed.extend(task.result() for task in batch)
        runtime.context.stage(f"已处理 {len(changed)}/{len(selected)} 份材料")
    return {"changed": changed}


async def review(state: CreditState, runtime: Runtime[CreditContext]):
    runtime.context.stage("正在核对材料与授信字段")
    case, materials, _, _ = state["input"]
    changed = {item["id"]: item for item in state["changed"]}
    current = [changed.get(item["id"], item) for item in materials]
    evidence = [
        {**item, "evidence_id": item["id"], "file_name": material["file_name"]}
        for material in current
        if material["included"] and material["status"] in {"complete", "review"}
        for item in material["evidence"]
    ]
    local = field_candidates(
        evidence,
        template_code=case["template_code"],
        company_name=case["company_name"],
    )
    scoped = scoped_sources(evidence, case["company_name"])
    suggested = await suggest_fields(runtime.context.model, scoped)
    suggested_ids = {item for candidate in suggested for item in candidate["evidence_ids"]}
    fields = {
        item["field_key"]: {
            **item,
            "model_supported": bool(set(item["evidence_ids"]) & suggested_ids),
        }
        for item in local
    }
    old = json.loads(case["result"]).get("fields", {})
    for key, field in old.items():
        if (
            field.get("source") == "manual"
            and key in fields
            and validate_review_value(
                key,
                field["value"],
                field["evidence_ids"],
                scoped,
            )
        ):
            fields[key] = field
    check = assess_case(case, current, fields)
    return {
        "result": {"fields": fields, "evidence": evidence, **check},
        "completed_run_id": runtime.context.run_id,
    }


def build_credit_workflow(checkpointer):
    graph = StateGraph(CreditState, context_schema=CreditContext)
    graph.add_node(load)
    graph.add_node(recognize)
    graph.add_node(review)
    graph.add_edge(START, "load")
    graph.add_edge("load", "recognize")
    graph.add_edge("recognize", "review")
    graph.add_edge("review", END)
    return graph.compile(checkpointer=checkpointer)
