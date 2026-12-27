"""Material recognition and evidence-backed credit review."""

import asyncio
import json
from dataclasses import dataclass
from typing import Annotated, TypedDict

from langgraph.channels import UntrackedValue
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.agents.due_diligence.credit import (
    MATERIAL_OPTIONS,
    extract_evidence,
    finance_basis,
    finance_inputs,
    normalize_name,
    review_sources,
    summarize,
)
from app.agents.due_diligence.extraction.routing import read_images
from app.agents.due_diligence.nodes.narrative import enrich
from app.agents.due_diligence.nodes.routing import professional_route
from app.agents.due_diligence.nodes.semantic_extraction import extract_material_fields
from app.agents.due_diligence.subagents.bank_flow.extraction.statements import has_title
from app.agents.due_diligence.subagents.bank_flow.graph.graph import build_bank_graph
from app.agents.due_diligence.subagents.bank_flow.nodes.analysis import inputs as bank_inputs
from app.agents.due_diligence.subagents.business.graph.graph import build_business_graph
from app.agents.due_diligence.subagents.business.nodes.analysis import inputs as business_inputs
from app.agents.due_diligence.subagents.finance import build_finance_graph, recalculate_finance
from app.agents.due_diligence.subagents.tax.extraction.documents import title_type
from app.agents.due_diligence.subagents.tax.graph.graph import build_tax_graph
from app.agents.due_diligence.subagents.tax.schemas import TYPES as TAX_TYPES
from app.nodes.document.parse import DocumentParseError
from app.schemas.conversation_turn import ConversationTurnResources

from ..subagents.basic_diligence.graph.graph import BASIC
from ..subagents.credit_report.extraction.pages import detect
from ..subagents.credit_report.graph.graph import evaluate as evaluate_credit
from ..subagents.credit_report.graph.graph import recognize_reports
from ..subagents.credit_report.schemas import TYPES as CREDIT_TYPES
from ..subagents.review_guidance import guide

FINANCE = build_finance_graph()
TAX = build_tax_graph()
BANK = build_bank_graph()
BUSINESS = build_business_graph()
PROFESSIONAL = {
    "basic_diligence": BASIC,
    "business": BUSINESS,
    "finance": FINANCE,
    "tax": TAX,
    "bank_flow": BANK,
}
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


def locally_identified(blocks):
    # An unknown scan must not be disclosed to identify whether it is credit data.
    content = normalize_name("".join(b.get("text", "") for b in blocks))
    return any(
        word in content
        for code, opt in MATERIAL_OPTIONS.items()
        if code not in CREDIT_TYPES | {"M99"}
        for word in (opt["name"], *opt["aliases"])
        if len(word) > 1
    ) or any(
        term in content
        for term in (
            "拟向贵行借款",
            "营业收入",
            "资产总计",
            "经营范围",
            "开户银行",
            "交易日期",
            "公民身份号码",
        )
    )


async def recognize(state: CreditState, runtime: Runtime[CreditContext]):
    case, materials, requested, _ = state["input"]
    selected = [item for item in materials if item["id"] in requested]
    file_slots = asyncio.Semaphore(MAX_IN_FLIGHT_MATERIALS)

    async def parse(item):
        async with file_slots:
            try:
                context = runtime.context
                type_id = (
                    item["type_id"]
                    if item.get("type_manual") or item.get("type_id") in CREDIT_TYPES
                    else "M99"
                )
                vision = context.model is not None and getattr(
                    context.resources, "diligence_vision", False
                )
                # Local read happens before any visual or semantic disclosure.
                blocks = await context.resources.parse_diligence({**item, "vision": False})
                type_id = detect(type_id, blocks, item.get("file_name", ""))
                uncertain = any(b.get("quality") == "partial" for b in blocks) or (
                    type_id == "M99" and not locally_identified(blocks)
                )
                if type_id in CREDIT_TYPES:
                    for b in blocks:
                        b.pop("image", None)
                elif vision and not uncertain and type_id != "M05":
                    if not any(b.get("image") for b in blocks) and any(
                        b.get("quality") == "ocr" for b in blocks
                    ):
                        blocks = await context.resources.parse_diligence({**item, "vision": True})
                    await read_images(blocks, context)
                for block in blocks:
                    block.setdefault("method", "ocr" if block.get("quality") == "ocr" else "local")
                model_entries, model_failed = [], False
                if type_id == "M99" and not item.get("type_manual") and has_title(blocks):
                    type_id = "M11"
                if (
                    context.model is not None
                    and type_id != "M11"
                    and type_id not in CREDIT_TYPES
                    and not uncertain
                ):
                    async with context.model_slots:
                        type_id, model_entries, model_failed = await extract_material_fields(
                            context.model, type_id, blocks
                        )
                if type_id == "M99" and not item.get("type_manual"):
                    type_id = title_type(blocks) or type_id
                if graph := PROFESSIONAL.get(professional_route(type_id)):
                    output = await graph.ainvoke(
                        {
                            "task": dict(
                                material_id=str(item["id"]),
                                type_id=type_id,
                                blocks=blocks,
                                model_entries=model_entries,
                                **(
                                    {"company_name": case.get("company_name", "")}
                                    if graph in (BUSINESS, BASIC)
                                    else {}
                                ),
                            )
                        },
                        config={"callbacks": []},
                        context=context,
                    )
                    evidence = output["evidence"]
                else:
                    evidence = extract_evidence(
                        item["id"],
                        type_id,
                        blocks,
                        model_entries=model_entries,
                        company_name=case.get("company_name", ""),
                    )
                complete = any(
                    item.get("field_key")
                    or item.get("credit")
                    or (graph is BASIC and item.get("source_field"))
                    or item.get("contract")
                    or item.get("detail")
                    or item.get("tax")
                    for item in evidence
                ) and all(
                    block.get("quality") != "partial"
                    and not block.get("tax_incomplete")
                    and not block.get("bank_errors")
                    and not block.get("business_errors")
                    for block in blocks
                )
                outcome = "complete" if type_id != "M99" and complete else "review"
                error = "DUE_DILIGENCE_EXTRACTION_FAILED" if model_failed and not complete else None
                if error and item.get("status") == "complete":
                    return {**item, "error": error}
                return {
                    **item,
                    "status": outcome,
                    "error": error,
                    "type_id": type_id,
                    "blocks": blocks,
                    "evidence": evidence,
                }
            except DocumentParseError as error:
                if item.get("status") == "complete":
                    return {**item, "error": error.code}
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
    if any(m.get("type_id") in CREDIT_TYPES for m in state["changed"]):
        for m in state["changed"]:
            if m["type_id"] in CREDIT_TYPES:
                old = next((x for x in materials if x["id"] == m["id"]), {})
                m["prior_credit"] = next(
                    (e["credit"] for e in old.get("evidence", []) if "credit" in e), {}
                )
        await recognize_reports(case, current, {str(mid) for mid in changed}, runtime.context)
        for m in state["changed"]:
            m.pop("prior_credit", None)
    return {"result": {"current": current}, "changed": state["changed"]}


async def investigate(state: CreditState, runtime: Runtime[CreditContext]):
    case, _, _, action = state["input"]
    runtime.context.stage("正在复算财务指标和经营明细")
    previous = json.loads(case["result"])
    materials = state["result"]["current"]
    result = await asyncio.to_thread(review_sources, case, materials, previous)
    sources = finance_inputs(result, materials, previous)
    prior_finance = sources["previous"]["prior"]
    if (
        action != "analyze"
        and prior_finance
        and previous.get("finance_basis") == finance_basis(sources)
    ):
        finance = prior_finance
    elif sources["materials"]:
        runtime.context.stage("正在按报表口径核验风险并生成财务评价")
        output = await FINANCE.ainvoke(
            {"sources": sources}, config={"callbacks": []}, context=runtime.context
        )
        finance = output["finance"]
    else:
        finance = recalculate_finance(**sources)
    tax_materials = [m for m in materials if m["included"] and m.get("type_id") in TAX_TYPES]
    tax = None
    if tax_materials:
        runtime.context.stage("正在核对纳税主体、申报与完税记录")
        scope = finance["report_scope"]
        metrics = finance["scopes"].get(scope, {}).get("metrics", [])
        comparable = [m for m in metrics if m["label"] in {"营业收入", "利润总额"}]
        tax_inputs = dict(
            result=dict(
                subject_key=result["subject_key"],
                modules={
                    "finance": {"report_scope": scope, "scopes": {scope: {"metrics": comparable}}}
                },
                evidence=[e for e in result["evidence"] if e["type_id"] in TAX_TYPES],
            ),
            materials=tax_materials,
            previous=dict(
                subject_key=previous.get("subject_key"),
                modules={"tax": previous.get("modules", {}).get("tax", {})},
                tax_decisions=previous.get("tax_decisions", {}),
            ),
        )
        output = await TAX.ainvoke(
            {"sources": tax_inputs, "update_ai": action == "analyze"},
            config={"callbacks": []},
            context=runtime.context,
        )
        tax = output["tax"]
    flow = None
    bank = bank_inputs(result, materials, previous)
    if bank["materials"]:
        runtime.context.stage("正在核对流水账户、余额、互转及经营收支")
        out = await BANK.ainvoke(
            {"sources": bank}, config={"callbacks": []}, context=runtime.context
        )
        flow = out["flow"]
    business = None
    sources = business_inputs(result, materials, previous, flow)
    if sources["materials"] or sources["decisions"]:
        runtime.context.stage("正在核对购销合同、发票及已确认经营收付")
        output = await BUSINESS.ainvoke(
            {"sources": sources}, config={"callbacks": []}, context=runtime.context
        )
        business = output["business"]
    runtime.context.stage("正在归集基础档案并执行六类交叉校验")
    result = await asyncio.to_thread(
        summarize, case, result, previous, finance, materials, tax, flow, business
    )
    runtime.context.stage("正在更新分析段落")
    await enrich(result, runtime.context, analysis_only=action == "analyze")
    await evaluate_credit(result, runtime.context)
    if action == "analyze":
        await guide(result, runtime.context)
    return {"result": result, "completed_run_id": runtime.context.run_id}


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
