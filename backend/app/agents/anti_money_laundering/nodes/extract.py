"""从本轮授权材料生成可回查片段与结构化事实。"""

import json
import re
from pathlib import PurePath

from langgraph.runtime import Runtime

from app.agents.anti_money_laundering.config import MAX_EXTRACTION_CALLS, MAX_MODEL_MATERIAL_CHARS
from app.agents.anti_money_laundering.graph.state import AmlAssessmentContext, AmlAssessmentState
from app.agents.anti_money_laundering.nodes.transactions import reconcile_ledger
from app.agents.anti_money_laundering.prompts import AML_EXTRACTION_PROMPT
from app.agents.anti_money_laundering.schemas import EvidenceRef, Extraction
from app.core.errors import AppError
from app.nodes.llm.prompts import invoke_prompt
from app.schemas.conversation_turn import TurnMaterial

PAGE = re.compile(r"^## 第 (\d+) 页(（OCR）)?\s*$", re.MULTILINE)
TABLE_SEPARATOR = re.compile(r"^\s*\|[|:\- ]+\|\s*$")
UNREADABLE = "本页有内容未能识别"


def _pdf_entries(content: str):
    pages = list(PAGE.finditer(content))
    if not pages:
        if content.strip():
            yield "PDF 第 1 页", content, False
        return
    for index, page in enumerate(pages):
        end = pages[index + 1].start() if index + 1 < len(pages) else len(content)
        yield f"PDF 第 {page[1]} 页", content[page.end():end], bool(page[2])


def _docx_entries(content: str):
    heading, paragraph, table = "", 0, 0
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if all(line.startswith("|") for line in lines):
            table += 1
            rows = [line for line in lines if not TABLE_SEPARATOR.fullmatch(line)]
            for index, row in enumerate(rows[1:], 1):
                label = f"预览表格 {table} 第 {index} 数据行"
                yield label, f"{rows[0]}\n{row}", False
        else:
            if lines[0].startswith("#"):
                heading = lines[0].lstrip("# ").strip()
            paragraph += 1
            yield f"{heading} 预览正文第 {paragraph} 段".strip(), block, False


def _material_evidence(material: TurnMaterial):
    content = material.content
    if material.ref.kind == "user_message":
        kind = "user_message"
        entries = [("用户提交的审核意见", content, False)]
    elif PurePath(material.title).suffix.lower() == ".pdf":
        kind = "pdf"
        entries = _pdf_entries(content)
    else:
        kind = "docx"
        entries = _docx_entries(content)
    serial = 0
    for location, text, ocr in entries:
        text = text.strip()
        for offset in range(0, len(text), 1000):
            serial += 1
            yield EvidenceRef(
                id=f"{material.ref.id}:T{serial}", source_id=material.ref.id, kind=kind,
                location=location, title=material.title, quote=text[offset:offset + 1000], ocr=ocr,
            )


def _batches(evidence: tuple[EvidenceRef, ...]) -> list[str]:
    batches: list[str] = []
    current: list[str] = []
    used = 2
    for source in evidence:
        value = json.dumps(
            {"id": source.id, "location": source.location, "text": source.quote},
            ensure_ascii=False, separators=(",", ":"),
        )
        if current and used + len(value) + 1 > MAX_MODEL_MATERIAL_CHARS:
            batches.append("[" + ",".join(current) + "]")
            current, used = [], 2
        current.append(value)
        used += len(value) + 1
    if current:
        batches.append("[" + ",".join(current) + "]")
    return batches


async def extract_and_reconcile(
    state: AmlAssessmentState, runtime: Runtime[AmlAssessmentContext],
) -> AmlAssessmentState:
    request = state["request"]
    ledger = reconcile_ledger(request.ledger, request.scope)
    evidence = {row.source.id: row.source for row in ledger.rows}
    evidence.update({issue.source.id: issue.source for issue in ledger.issues})
    if ledger.issues:
        return {"ledger": ledger, "evidence": evidence, "facts": (), "gaps": ()}
    text_evidence = tuple(
        source for material in (request.diligence, *request.supporting)
        for source in _material_evidence(material)
    )
    evidence.update({source.id: source for source in text_evidence})
    batches = _batches(text_evidence)
    gaps = []
    if not any(source.source_id == request.diligence.ref.id for source in text_evidence):
        gaps.append("尽调材料没有可回查的正文")
    if UNREADABLE in request.diligence.content:
        gaps.append("核心尽调材料含未识别页，请补充清晰原件")
    if len(batches) > MAX_EXTRACTION_CALLS:
        gaps.append("材料超出单轮事实提取额度，请缩小材料范围")
    facts = []
    if not gaps:
        for batch in batches:
            try:
                result = await invoke_prompt(
                    runtime.context.model, AML_EXTRACTION_PROMPT, {"material": batch},
                    output_schema=Extraction, max_input_chars=20_000,
                )
                facts.extend(Extraction.model_validate(result).facts)
            except (ValueError, TypeError) as exc:
                raise AppError("AGENT_OUTPUT_INVALID", "反洗钱事实提取结果无效", 502) from exc
    return {"ledger": ledger, "evidence": evidence, "facts": tuple(facts), "gaps": tuple(gaps)}
