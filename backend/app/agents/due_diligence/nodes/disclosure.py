"""单一模型出站入口，仅传递经过本机语法验证的数值以及本次调用的一次性编号。"""

import asyncio
import json
import re
from contextvars import Context
from uuid import uuid4

from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agents.due_diligence.credit import FINANCIAL, MONEY, PERIOD, validate_review_value


class ModelEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    evidence_id: str
    field_key: str
    value: str
    unit: str
    period: str


class ModelResult(BaseModel):
    candidates: list[ModelEvidence] = Field(max_length=128)


def _project(source):
    key, value = source.get("field_key"), source.get("value")
    if source.get("mixed_subjects") or source.get("quality") or not isinstance(value, str):
        return None
    if not source.get("source_field") or not source.get("locator"):
        return None
    if not any(v.strip() == value for v in re.split(r"[：:\t]", source.get("text", ""))[1:]):
        return None
    period, unit = "", ""
    if key in FINANCIAL or key == "申请授信额度":
        match = re.fullmatch(MONEY, value)
        if not match:
            return None
        unit = match[2]
        if key in FINANCIAL:
            period = source.get("period", "")
            if not re.fullmatch(PERIOD, period):
                return None
    elif key == "利率_借款人申请" and re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,4})?%", value):
        unit = "%"
    elif key == "期限_借款人申请" and (
        match := re.fullmatch(r"[1-9][0-9]{0,2}(个月|月|年|天)", value)
    ):
        unit = match[1]
    elif key == "员工人数" and re.fullmatch(r"[1-9][0-9]{0,4}人?", value):
        unit = "人"
    else:
        return None
    return {"field_key": key, "value": value, "unit": unit, "period": period}


def build_model_evidence(parsed_materials):
    return tuple(
        ModelEvidence(evidence_id=uuid4().hex, **projection)
        for row in parsed_materials
        if (projection := _project(row))
    )


def validate_candidates(model_result, supplied_evidence, local_sources):
    items = (
        model_result.candidates
        if isinstance(model_result, ModelResult)
        else (model_result.get("candidates", []) if isinstance(model_result, dict) else [])
    )
    if not isinstance(items, list) or len(items) > 128:
        return []
    supplied = {e.evidence_id: e for e in supplied_evidence}
    verified = {}
    for raw in items:
        try:
            candidate = ModelEvidence.model_validate(raw)
        except ValidationError:
            continue
        local = local_sources.get(candidate.evidence_id)
        if supplied.get(candidate.evidence_id) != candidate or not local:
            continue
        if _project(local) != candidate.model_dump(exclude={"evidence_id"}):
            continue
        if not validate_review_value(candidate.field_key, candidate.value, [local["id"]], [local]):
            continue
        verified[local["id"]] = {
            "field_key": candidate.field_key,
            "value": candidate.value,
            "original_value": candidate.value,
            "evidence_ids": [local["id"]],
            "confirmed": False,
            "source": "model",
        }
    return list(verified.values())


async def suggest_fields(model, evidence):
    if model is None:
        return []
    safe_sources = [e for e in evidence if _project(e)]
    suggestions = []
    for start in range(0, len(safe_sources), 128):
        sources = safe_sources[start : start + 128]
        permitted = build_model_evidence(sources)
        lookup = {item.evidence_id: row for item, row in zip(permitted, sources, strict=True)}
        payload = json.dumps([item.model_dump() for item in permitted], ensure_ascii=False)

        async def invoke(payload=payload):
            json_mode = getattr(model, "structured_output_method", None) == "json_mode"
            options = {"method": "json_mode"} if json_mode else {}
            messages = [
                (
                    "system",
                    "从已提供的材料证据中选取可直接核验的候选。保留原证据编号、字段、数值、单位和期间。"
                    "缺少明确依据时省略该项。以 JSON 对象返回 candidates 数组。",
                ),
                ("human", payload),
            ]
            with tracing_context(enabled=False):
                target = model.with_structured_output(ModelResult, **options)
                return await target.ainvoke(
                    messages, config={"callbacks": [], "metadata": {}, "tags": []}
                )

        try:
            # LangGraph's runnable config may contain callbacks, metadata and private state.
            raw = await asyncio.create_task(invoke(), context=Context())
        except Exception:
            continue
        suggestions.extend(validate_candidates(raw, permitted, lookup))
    return suggestions
