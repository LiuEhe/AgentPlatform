"""尽调指令、范围补参和本会话的材料准入。"""

import json
import re
from collections.abc import Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import ValidationError

from app.agents.due_diligence.prompts import DUE_DILIGENCE_ARGUMENTS_PROMPT
from app.agents.due_diligence.schemas import (
    DueDiligenceAction,
    DueDiligenceArguments,
    DueDiligenceInput,
    DueDiligenceMaterial,
    InvestigationScope,
    MaterialCategory,
    PendingDueDiligence,
    PreparedDueDiligence,
    date_in,
    normalize_identity,
)
from app.core.errors import AppError
from app.nodes.llm.prompts import invoke_prompt
from app.schemas.conversation_turn import (
    MaterialDescriptor,
    MaterialReader,
    MaterialReference,
    TurnMessage,
)

_COMMAND = re.compile(r"^\s*(发起尽调|补充尽调)(?=$|[\s：:，,。；;])")
_DECLARATION = re.compile(r"材料类别\s*[：:]\s*([^\r\n。；;]+)")
_REVOKED = re.compile(
    r"真实内部|内部(?:资料|材料|文件|附件|数据)|(?:附件|资料|材料).{0,10}(?:未公开|非公开|涉密)"
    r"|保密材料|声明有误|撤回声明"
)
_CATEGORIES: dict[str, MaterialCategory] = {
    "公开": "public",
    "公开披露": "public",
    "合成": "synthetic",
    "合成样本": "synthetic",
    "公开及合成": "public_or_synthetic",
}
_SCOPE_FIELDS = {
    "entity": "企业法定名称",
    "jurisdiction": "注册辖区",
    "purpose": "调查目的",
    "as_of": "调查截止日",
    "timezone": "时区",
}


def due_diligence_command(text: str) -> str | None:
    match = _COMMAND.match(text)
    return match[1] if match else None


def _declared_category(text: str, previous: MaterialCategory | None) -> MaterialCategory | None:
    if _REVOKED.search(text):
        return None
    declared = _DECLARATION.findall(text)
    if declared:
        return _CATEGORIES.get(declared[0].strip()) if len(declared) == 1 else None
    if re.search(
        r"(?:^|[\n。；;])\s*本轮(?:所选|[一二两三四五六七八\d]+份)?附件均为交易所公开披露(?=$|[。；;\n])",
        text,
    ):
        return "public"
    return previous


def _select_materials(
    message: TurnMessage,
    catalog: Sequence[MaterialDescriptor],
    previous: tuple[MaterialReference, ...],
) -> tuple[tuple[MaterialReference, ...], str | None]:
    sources = {item.ref.id: item for item in catalog if item.ref.kind == "document"}
    if any(identifier not in sources for identifier in message.document_ids):
        raise AppError("MATERIAL_NOT_FOUND", "会话材料不存在，请重新选择", 404)
    selected = dict.fromkeys(message.document_ids)
    named = {}
    for item in sources.values():
        if item.title in message.content:
            named.setdefault(item.title, []).append(item.ref.id)
    for ids in named.values():
        if len(ids) == 1:
            selected[ids[0]] = None
        elif sum(identifier in selected for identifier in ids) != 1:
            return previous, "有同名附件，请在本轮明确选中其中一份。"
    refs = tuple(sources[identifier].ref for identifier in selected) if selected else previous
    if any(ref.id not in sources for ref in refs):
        raise AppError("MATERIAL_NOT_FOUND", "会话材料不存在，请重新选择", 404)
    if not refs or any(
        not sources[ref.id].title.lower().endswith((".pdf", ".xlsx")) for ref in refs
    ):
        return refs, "请用「补充尽调」提供或选择本会话的 PDF、XLSX 附件。"
    return refs, None


async def prepare_due_diligence(
    model: BaseChatModel,
    message: TurnMessage,
    catalog: Sequence[MaterialDescriptor],
    previous: PendingDueDiligence | None,
) -> DueDiligenceAction:
    if due_diligence_command(message.content) == "补充尽调" and previous is None:
        return DueDiligenceAction(question="请先用「发起尽调」开始调查。")
    if due_diligence_command(message.content) == "发起尽调":
        previous = None
    pending = previous or PendingDueDiligence()
    refs, question = _select_materials(message, catalog, pending.refs)
    unchanged = set(ref.id for ref in refs) == set(ref.id for ref in pending.refs)
    category = _declared_category(message.content, pending.category if unchanged else None)
    pending = pending.model_copy(
        update={
            "refs": refs,
            "category": category if not question else None,
            "confirmed_entity": (unchanged and pending.confirmed_entity)
            or "本轮附件均属于调查主体" in message.content,
        }
    )
    if question or not category:
        return DueDiligenceAction(
            pending=pending,
            question=question
            or (
                "试点受理公开披露和合成资料。请用「补充尽调」声明「材料类别：公开」或「材料类别：合成」。"
            ),
        )
    chosen = [item for item in catalog if item.ref in refs]
    names = [item.title for item in chosen]
    payload = json.dumps(
        {
            "message": message.content,
            "filenames": names,
            "confirmed": pending.arguments.model_dump(mode="json"),
        },
        ensure_ascii=False,
    )
    try:
        raw = await invoke_prompt(
            model,
            DUE_DILIGENCE_ARGUMENTS_PROMPT,
            {"content": payload},
            output_schema=DueDiligenceArguments,
            max_input_chars=24000,
        )
        new = DueDiligenceArguments.model_validate(raw)
    except Exception:
        raise AppError(
            "CONVERSATION_INTENT_FAILED", "暂时无法读取尽调参数，请换个说法重试", 502
        ) from None
    dates = {
        ref: value
        for ref, value in pending.confirmed_available_dates.items()
        if any(chosen_ref.id == ref for chosen_ref in refs)
    }
    for item in chosen:
        value = new.available_dates.get(item.title)
        if value and names.count(item.title) == 1 and item.title in message.content:
            if date_in(value, message.content):
                dates[item.ref.id] = value
    extracted = new.model_dump(exclude_none=True, exclude={"available_dates"})
    user_text = normalize_identity(message.content)
    for key in ("entity", "identifier"):
        value = extracted.get(key)
        if value and normalize_identity(value) not in user_text:
            del extracted[key]
    args = DueDiligenceArguments.model_validate(
        pending.arguments.model_dump(exclude={"available_dates"}) | extracted
    )
    pending = pending.model_copy(update={"arguments": args, "confirmed_available_dates": dates})
    missing = [label for key, label in _SCOPE_FIELDS.items() if not getattr(args, key)]
    if missing:
        return DueDiligenceAction(
            pending=pending, question="请用「补充尽调」提供：" + "、".join(missing) + "。"
        )
    try:
        scope = InvestigationScope.model_validate(args.model_dump(exclude={"available_dates"}))
    except ValidationError:
        return DueDiligenceAction(
            pending=pending, question="请用「补充尽调」核对企业名称、调查日期和时区。"
        )
    return DueDiligenceAction(
        pending=pending,
        prepared=PreparedDueDiligence(
            scope=scope,
            refs=refs,
            category=category,
            confirmed_entity=pending.confirmed_entity,
            available_dates=dates,
        ),
    )


async def load_due_diligence_input(
    prepared: PreparedDueDiligence,
    read_materials: MaterialReader,
) -> DueDiligenceInput:
    sources = await read_materials(prepared.refs)
    if tuple(source.ref for source in sources) != prepared.refs:
        raise AppError("MATERIAL_NOT_FOUND", "会话材料不存在，请重新选择", 404)
    return DueDiligenceInput(
        **prepared.scope.model_dump(),
        materials=tuple(
            DueDiligenceMaterial(
                id=item.ref.id,
                title=item.title,
                content=item.content,
                category=prepared.category,
                confirmed_available_on=prepared.available_dates.get(item.ref.id),
                confirmed_entity=prepared.confirmed_entity,
            )
            for item in sources
        ),
    )
