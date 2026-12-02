"""反洗钱显式指令、范围和附件选择。"""

import re
from dataclasses import dataclass
from pathlib import PurePath
from typing import Literal
from uuid import UUID

from app.agents.anti_money_laundering.nodes.transactions import customer_key, infer_ledger_scope
from app.agents.anti_money_laundering.schemas import AmlAssessmentInput, AmlScope
from app.core.errors import AppError
from app.schemas.conversation_turn import (
    ConversationTurnInput,
    MaterialReader,
    MaterialReference,
    TurnMaterial,
)

Action = Literal["start", "supplement", "accept", "return"]
COMMANDS: dict[str, Action] = {
    "发起反洗钱审核": "start",
    "补充反洗钱审核": "supplement",
    "确认反洗钱审核": "accept",
    "退回反洗钱审核": "return",
}
SCOPE_FIELDS = {"账号": "account", "起始日期": "start", "截止日期": "end", "时区": "timezone"}
FIELDS = {
    "start": {*SCOPE_FIELDS, "客户名称", "材料类别", "审核意见", "尽调文件ID"},
    "supplement": {"材料类别", "审核意见", "尽调文件ID"},
    "accept": {"草稿运行ID", "复核意见"},
    "return": {"草稿运行ID", "复核意见"},
}


@dataclass(frozen=True)
class AmlCommand:
    action: Action
    fields: dict[str, str]


@dataclass(frozen=True)
class AssessmentSelection:
    ledger: str
    diligence: str
    supporting: tuple[str, ...]


class ScopeInferenceError(ValueError):
    """由单一流水无法可靠推导案件主账户或覆盖日期。"""


def invalid(message: str) -> AppError:
    return AppError("INVALID_AGENT_INPUT", message, 422)


def parse_aml_command(content: str) -> AmlCommand | None:
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    action = COMMANDS.get(lines[0].rstrip("。:：")) if lines else None
    if action is None:
        return None
    fields = {}
    for line in lines[1:]:
        pair = re.split("[:：]", line, maxsplit=1)
        field = pair[0].strip()
        if len(pair) != 2 or field not in FIELDS[action] or field in fields:
            raise invalid("反洗钱指令字段无效或重复")
        fields[field] = pair[1].strip()
    return AmlCommand(action, fields)


def select_scope(command: AmlCommand) -> AmlScope | None:
    fields = command.fields
    if fields.get("材料类别") != "合成":
        raise invalid("请明确声明材料类别为合成")
    if "客户名称" in fields:
        customer = fields["客户名称"]
        if not customer_key(customer) or len(customer) > 100:
            raise invalid("请输入 1 至 100 字的客户名称")
        if SCOPE_FIELDS.keys() & fields.keys():
            raise invalid("客户名称方式由流水确定账号和日期，请去掉手工范围字段")
        return None
    if any(not fields.get(label) for label in SCOPE_FIELDS):
        return None
    if any(not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fields[label])
           for label in ("起始日期", "截止日期")):
        raise invalid("调查日期应使用 YYYY-MM-DD")
    try:
        values = {name: fields[label] for label, name in SCOPE_FIELDS.items()}
        return AmlScope.model_validate(values)
    except ValueError as exc:
        raise invalid("反洗钱调查账号、日期或时区无效") from exc


def select_materials(
    command: AmlCommand, turn: ConversationTurnInput,
) -> AssessmentSelection | None:
    file_ids = turn.message.document_ids
    if len(file_ids) > 8 or len(file_ids) != len(set(file_ids)):
        raise invalid("所选材料须为不重复的本会话附件")
    catalog = {item.ref.id: item for item in turn.material_catalog if item.ref.kind == "document"}
    if any(file_id not in catalog for file_id in file_ids):
        raise AppError("MATERIAL_NOT_FOUND", "本会话材料不存在", 404)
    ledger, text = [], []
    for id_ in file_ids:
        ext = PurePath(catalog[id_].title).suffix.lower()
        if ext == ".xlsx":
            ledger.append(id_)
        elif ext in {".docx", ".pdf"}:
            text.append(id_)
        else:
            raise invalid("反洗钱材料支持 XLSX 流水和 PDF 或 DOCX 尽调及支撑材料")
    selected = command.fields.get("尽调文件ID")
    if selected and selected not in text:
        raise invalid("尽调文件 ID 须指向本轮选中的 PDF 或 DOCX")
    if len(ledger) > 1:
        raise invalid("每轮只接受一份交易流水 XLSX")
    if not ledger or not text or (len(text) > 1 and not selected):
        return None
    diligence = selected or text[0]
    return AssessmentSelection(ledger[0], diligence, tuple(id_ for id_ in text if id_ != diligence))


def review_target(
    command: AmlCommand, turn: ConversationTurnInput, current: str | None,
) -> str:
    reference = command.fields.get("草稿运行ID", "")
    try:
        reference = str(UUID(reference))
    except ValueError as exc:
        raise invalid("请提供当前草稿的有效运行 ID") from exc
    if reference != current or turn.message.document_ids:
        raise invalid("只能复核当前草稿，复核指令不接受附件")
    if command.action == "return" and not command.fields.get("复核意见"):
        raise invalid("退回当前草稿时请填写复核意见")
    return reference


async def read_selected(
    selection: AssessmentSelection, scope: AmlScope | None, reader: MaterialReader,
    audit_message_id: str | None, *, customer_name: str = "",
) -> AmlAssessmentInput:
    documents = tuple(MaterialReference(kind="document", id=id_) for id_ in (
        selection.ledger, selection.diligence, *selection.supporting,
    ))
    refs = documents + ((MaterialReference(kind="user_message", id=audit_message_id),)
                        if audit_message_id else ())
    materials = await reader(refs)
    if tuple(material.ref for material in materials) != refs:
        raise AppError("MATERIAL_NOT_FOUND", "本会话所选材料不可用", 404)
    if scope is None:
        try:
            scope = infer_ledger_scope(materials[0], customer_name)
        except (ValueError, TypeError) as exc:
            message = str(exc) if type(exc) is ValueError else "流水账号或交易日期格式无效"
            raise ScopeInferenceError(message) from exc
    supporting = list(materials[2:len(documents)])
    if audit_message_id:
        audit = materials[-1]
        command = parse_aml_command(audit.content)
        note = command.fields.get("审核意见", "") if command else ""
        if note:
            supporting.append(TurnMaterial(ref=audit.ref, title="审核意见", content=note))
    return AmlAssessmentInput(
        scope=scope, ledger=materials[0], diligence=materials[1], supporting=tuple(supporting),
    )
