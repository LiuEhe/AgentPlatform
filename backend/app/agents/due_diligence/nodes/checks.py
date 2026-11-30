"""按已准入的证据片段提取财务候选，限制请求范围和次数。"""

import json
import re

from langgraph.runtime import Runtime

from app.agents.due_diligence.config import MAX_PROMPT_CALLS, MAX_PROMPT_CHARS
from app.agents.due_diligence.graph.state import DueDiligenceContext, DueDiligenceState
from app.agents.due_diligence.nodes.materials import split_material
from app.agents.due_diligence.prompts import FACT_PROMPT
from app.agents.due_diligence.schemas import Findings
from app.core.errors import AppError
from app.nodes.llm.context import ContextItem, build_context
from app.nodes.llm.prompts import invoke_prompt

_CHECK_TERMS = re.compile(
    r"营业收入|经营活动产生的现金流|total revenue|net sales"
    r"|carrier\s*&\s*freight|承运运费|contract[^\n]*spot[^\n]*online",
    re.IGNORECASE,
)


async def check_financials(
    state: DueDiligenceState,
    runtime: Runtime[DueDiligenceContext],
) -> DueDiligenceState:
    admitted = set(state["admitted"])
    segments = tuple(
        segment
        for material in state["request"].materials
        if material.id in admitted
        for segment in split_material(material)
    )
    pending = [
        ContextItem(
            "segments",
            {
                **segment.model_dump(),
                "role": state["headers"][segment.material_id].role,
                "report_period": state["headers"][segment.material_id].period,
            },
            order,
        )
        for order, segment in enumerate(segments)
    ]
    pending.sort(
        key=lambda item: (
            not bool(_CHECK_TERMS.search(item.value["text"])),
            item.order,
        )
    )
    calls, candidates, disclosures = state["calls"], [], []
    omitted = [
        material.id
        for material in state["request"].materials
        if material.id in admitted and not any(s.material_id == material.id for s in segments)
    ]
    while pending and calls < MAX_PROMPT_CALLS:
        chunk = build_context(
            {"segments": []},
            required_items=[],
            optional_items=pending,
            max_chars=MAX_PROMPT_CHARS // 2,
            omission_note="其余资料按批检查",
        ).payload
        selected = {value["id"] for value in chunk["segments"]}
        if not selected:
            break
        try:
            raw = await invoke_prompt(
                runtime.context.model,
                FACT_PROMPT,
                {"content": json.dumps(chunk, ensure_ascii=False, separators=(",", ":"))},
                output_schema=Findings,
                max_input_chars=MAX_PROMPT_CHARS,
            )
            response = Findings.model_validate(raw)
        except Exception:
            raise AppError("MODEL_ERROR", "尽调财务候选提取失败", 502) from None
        candidates.extend(fact for fact in response.facts if fact.segment_id in selected)
        disclosures.extend(item for item in response.disclosures if item.segment_id in selected)
        pending = [item for item in pending if item.value["id"] not in selected]
        calls += 1
    omitted.extend(item.value["id"] for item in pending)
    return {
        "segments": segments,
        "candidates": tuple(candidates),
        "disclosure_candidates": tuple(disclosures),
        "omitted": tuple(omitted),
        "calls": calls,
    }
