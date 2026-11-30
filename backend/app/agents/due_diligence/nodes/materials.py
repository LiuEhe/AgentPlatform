"""登记材料、核验主体与时点，并保留原件定位。"""

import json
import re
import unicodedata

from langgraph.runtime import Runtime

from app.agents.due_diligence.config import MAX_PROMPT_CHARS
from app.agents.due_diligence.graph.state import DueDiligenceContext, DueDiligenceState
from app.agents.due_diligence.prompts import HEADER_PROMPT
from app.agents.due_diligence.schemas import (
    DueDiligenceClarification,
    DueDiligenceMaterial,
    MaterialHeader,
    Segment,
    date_in,
    normalize_identity,
)
from app.core.errors import AppError
from app.nodes.llm.prompts import invoke_prompt

_SECTION = re.compile(r"^## (第 \d+ 页(?:（OCR）)?|工作表 .+)$", re.MULTILINE)
_REPLACEMENT = re.compile(r"supersed|replac|取代|替代|重发|修订|更正", re.IGNORECASE)


def compact(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _header_excerpt(content: str) -> str:
    if len(content) <= 4600:
        return content
    head = content[:3000]
    lines = [
        line
        for line in content[3000:].splitlines()
        if (_REPLACEMENT.search(line) or re.search(r"\d{4}年\s*\d{1,2}月\s*\d{1,2}日", line))
    ]
    return head + "\n" + "\n".join(lines)[:1100] + "\n" + content[-500:]


async def register_materials(
    state: DueDiligenceState,
    runtime: Runtime[DueDiligenceContext],
) -> DueDiligenceState:
    headers = {}
    for material in state["request"].materials:
        excerpt = _header_excerpt(material.content)
        try:
            raw = await invoke_prompt(
                runtime.context.model,
                HEADER_PROMPT,
                {
                    "content": json.dumps(
                        {"title": material.title, "excerpt": excerpt}, ensure_ascii=False
                    )
                },
                output_schema=MaterialHeader,
                max_input_chars=MAX_PROMPT_CHARS,
            )
            header = MaterialHeader.model_validate(raw)
        except Exception:
            raise AppError("MODEL_ERROR", "尽调材料信息提取失败", 502) from None
        if not (
            header.available_on
            and header.date_quote
            and compact(header.date_quote) in compact(excerpt)
            and date_in(header.available_on, header.date_quote)
        ):
            header.available_on = material.confirmed_available_on
            header.date_origin = "user" if header.available_on else None
        else:
            header.date_origin = "document"
        if not (
            header.replaces_on
            and header.replacement_quote
            and compact(header.replacement_quote) in compact(excerpt)
            and _REPLACEMENT.search(header.replacement_quote)
            and date_in(header.replaces_on, header.replacement_quote)
            and header.date_origin == "document"
            and header.available_on
            and header.available_on > header.replaces_on
        ):
            header.replaces_on = None
        identity = normalize_identity(excerpt)
        if not header.entity or normalize_identity(header.entity) not in identity:
            header.entity = ""
        if not header.identifier or normalize_identity(header.identifier) not in identity:
            header.identifier = ""
        headers[material.id] = header
    return {"headers": headers, "calls": len(headers)}


def screen_materials(state: DueDiligenceState) -> DueDiligenceState:
    request = state["request"]
    headers = state["headers"]
    admitted, exclusions = [], {}
    identity_supported = False
    for material in request.materials:
        header = headers[material.id]
        source_name = normalize_identity(header.entity)
        name_matches = bool(source_name and source_name == normalize_identity(request.entity))
        code_matches = bool(
            request.identifier
            and normalize_identity(header.identifier) == normalize_identity(request.identifier)
        )
        if not header.available_on:
            exclusions[material.id] = "可用日期待复核"
        elif header.available_on > request.as_of:
            exclusions[material.id] = "晚于调查截止日"
        elif (
            header.entity
            and not name_matches
            or request.identifier
            and header.identifier
            and not code_matches
            or not (name_matches or code_matches or material.confirmed_entity)
        ):
            exclusions[material.id] = "原件主体与调查对象不符或尚无法核对"
        else:
            admitted.append(material.id)
            identity_supported |= name_matches or code_matches
    if not identity_supported:
        return {
            "outcome": DueDiligenceClarification(
                question="当前可用原件无法核实调查主体。请用「补充尽调」确认法定名称、标识或提供对应原件及可用日期。"
            )
        }
    superseded = {}
    for new_id in admitted:
        new = headers[new_id]
        if not (
            new.replaces_on
            and new.period
            and new.role in {"monthly_report", "financial_statement", "disclosure"}
        ):
            continue
        for old_id in admitted:
            old = headers[old_id]
            if old.available_on == new.replaces_on and (old.period, old.role) == (
                new.period,
                new.role,
            ):
                superseded[old_id] = new_id
    return {"admitted": tuple(admitted), "exclusions": exclusions, "superseded": superseded}


def split_material(material: DueDiligenceMaterial) -> tuple[Segment, ...]:
    sections = list(_SECTION.finditer(material.content))
    segments = []
    for index, section in enumerate(sections):
        label = section[1]
        end = sections[index + 1].start() if index + 1 < len(sections) else len(material.content)
        lines = material.content[section.end() : end].strip().splitlines()
        header = "\n".join(lines[:12]) if label.startswith("工作表") else "\n".join(lines[:5])
        group, size = [], 0
        for line in lines:
            if group and size + len(line) > 4200:
                segments.append(_segment(material.id, len(segments), label, group))
                group, size = [header], len(header)
            group.append(line)
            size += len(line) + 1
        if group:
            segments.append(_segment(material.id, len(segments), label, group))
    return tuple(segments)


def _segment(material_id: str, index: int, label: str, lines: list[str]) -> Segment:
    return Segment(
        id=f"{material_id}:{index + 1}",
        material_id=material_id,
        location=label,
        text="\n".join(lines),
        ocr="（OCR）" in label or "核对原件" in "\n".join(lines),
    )
