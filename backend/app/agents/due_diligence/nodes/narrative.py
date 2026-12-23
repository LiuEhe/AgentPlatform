"""模型只能建议用途或选择既有指标，不得返回计算值。"""

import json
import re

from pydantic import BaseModel, ConfigDict, Field

from app.agents.due_diligence.nodes.disclosure import call_material_model
from app.agents.due_diligence.prompts import ANALYSIS, CLASSIFY
from app.agents.due_diligence.subagents.bank_flow.schemas import CATEGORIES


class Suggestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(max_length=180)
    category: str = Field(max_length=12)
    reason: str = Field(max_length=160)


class Classification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[Suggestion] = Field(max_length=40)


class Paragraph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chapter: str = Field(max_length=80)
    text: str = Field(max_length=500)


class Commentary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paragraphs: list[Paragraph] = Field(max_length=10)


def verified_text(text, allowed):
    refs = re.findall(r"\{\{(m[a-f0-9]{12})\}\}", text)
    plain = re.sub(r"\{\{m[a-f0-9]{12}\}\}", "", text)
    if (
        not refs
        or not set(refs) <= allowed.keys()
        or re.search(
            r"[\d{}%％零〇一二三四五六七八九十百千万亿两壹贰叁肆伍陆柒捌玖拾佰仟半倍\x00-\x1f]|审批通过|建议授信",
            plain,
        )
    ):
        return ""
    for ref in refs:
        m = allowed[ref]
        text = text.replace(
            "{{" + ref + "}}", f"（{m['period']} {m['label']} {m['value']}{m['unit']}）"
        )
    return text


async def enrich(result, context, *, analysis_only=False):
    if context.model is None:
        return

    async def invoke(schema, instruction, payload):
        try:
            async with context.model_slots:
                answer = await call_material_model(
                    context.model, schema, instruction, json.dumps(payload, ensure_ascii=False)
                )
            return schema.model_validate(answer)
        except Exception:
            result["analysis"]["model_error"] = True
            return None

    result["analysis"]["model_error"] = False
    unknown = {
        row["id"]: row
        for row in result["details"]["transactions"]
        if row["review_state"] == "pending"
        and row["category"] == "待分类"
        and row["memo"]
        and not row.get("suggestion")
    }
    if unknown and not analysis_only:
        batch = {k: r["memo"][:100] for k, r in list(unknown.items())[:40]}
        answer = await invoke(Classification, CLASSIFY, {"categories": CATEGORIES, "memos": batch})
        if answer:
            for row in answer.rows:
                if row.id in batch and row.category in CATEGORIES and row.reason in batch[row.id]:
                    unknown[row.id]["suggestion"] = row.category
                    unknown[row.id]["basis"] = row.reason
                    result.setdefault("suggestions", {})[row.id] = {
                        "suggestion": row.category,
                        "basis": row.reason,
                    }
    analysis = result["analysis"]
    metrics = {m["id"]: m for m in analysis["metrics"] if m["value"] is not None}
    chapters = {
        ch["key"]: ch
        for ch in analysis["chapters"]
        if ch["metric_ids"]
        and not ch["confirmed"]
        and not ch.get("text")
        and ch["key"] not in result.get("overrides", {})
        and ch["key"] not in result.get("scope_overrides", {})
    }
    if not chapters:
        return
    payload = {
        key: [
            {k: metrics[ref][k] for k in ("id", "label", "period", "value", "unit")}
            for ref in ch["metric_ids"]
        ]
        for key, ch in chapters.items()
    }
    answer = await invoke(Commentary, ANALYSIS, payload)
    if answer:
        for paragraph in answer.paragraphs:
            chapter = chapters.get(paragraph.chapter)
            if chapter and paragraph.chapter not in result["decisions"]["chapters"]:
                value = verified_text(
                    paragraph.text, {k: metrics[k] for k in chapter["metric_ids"]}
                )
                if value:
                    chapter["text"] = value
                    result["narratives"][paragraph.chapter] = value
