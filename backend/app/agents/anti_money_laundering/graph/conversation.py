"""按成功归档的会话状态执行研判与人工复核。"""

import logging
from dataclasses import dataclass
from typing import Annotated, Literal, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.channels import UntrackedValue
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

from app.agents.anti_money_laundering.graph.state import AmlAssessmentContext
from app.agents.anti_money_laundering.nodes.report import finalize_report, returned_report
from app.agents.anti_money_laundering.schemas import AmlOutcome, AmlScope
from app.agents.anti_money_laundering.turn_inputs import (
    AmlCommand,
    AssessmentSelection,
    ScopeInferenceError,
    invalid,
    parse_aml_command,
    read_selected,
    review_target,
    select_materials,
    select_scope,
)
from app.core.errors import AppError
from app.core.observability import request_log_suffix
from app.schemas.conversation_turn import ConversationTurnInput, ConversationTurnResources

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AmlConversationContext:
    turn: ConversationTurnInput
    resources: ConversationTurnResources
    model: BaseChatModel


class AmlConversationState(TypedDict, total=False):
    phase: Literal["needs_materials", "pending_review", "finalized"]
    scope: dict[str, object]
    customer_name: str
    selected_document_ids: list[str]
    audit_message_id: str | None
    draft_run_id: str | None
    last_completed_run_id: str | None
    command: Annotated[AmlCommand, UntrackedValue(AmlCommand)]
    selection: Annotated[AssessmentSelection, UntrackedValue(AssessmentSelection)]
    reply: Annotated[str, UntrackedValue(str)]


def prepare_turn(
    state: AmlConversationState, runtime: Runtime[AmlConversationContext],
) -> AmlConversationState:
    turn = runtime.context.turn
    command = parse_aml_command(turn.message.content)
    if command is None:
        return {"reply": "请使用「发起反洗钱审核」「补充反洗钱审核」或复核指令。"}
    if command.action in {"accept", "return"}:
        current = state.get("draft_run_id") if state.get("phase") == "pending_review" else None
        review_target(command, turn, current)
        return {"command": command}
    if command.action == "start":
        if state.get("scope"):
            raise invalid("当前会话已有调查范围，请补充材料或复核当前草稿")
        scope = select_scope(command)
        customer_name = command.fields.get("客户名称", "")
        if scope is None and not customer_name:
            return {
                "phase": "needs_materials",
                "reply": "待补调查范围。请在发起指令中提供账号、起始日期、截止日期和时区。",
            }
    else:
        customer_name = state.get("customer_name", "")
        if state.get("phase") != "needs_materials" or not (state.get("scope") or customer_name):
            raise invalid("当前会话没有已确定范围的待补审核")
        if command.fields.get("材料类别", "合成") != "合成":
            raise invalid("本轮材料类别须为合成")
        scope = AmlScope.model_validate(state["scope"]) if state.get("scope") else None
    selection = select_materials(command, turn)
    update: AmlConversationState = {}
    if customer_name:
        update["customer_name"] = customer_name
    if scope is not None:
        update["scope"] = scope.model_dump(mode="json")
    if "审核意见" in command.fields:
        update["audit_message_id"] = turn.message.id if command.fields["审核意见"] else None
    if selection is None:
        return {
            **update, "phase": "needs_materials",
            "reply": (
                "待补审核材料。请选取一份 XLSX 流水及至少一份尽调表，"
                "多份文档时指定尽调文件 ID。"
            ),
        }
    return {
        **update, "command": command, "selection": selection,
        "selected_document_ids": list(turn.message.document_ids),
    }


async def apply_review(
    state: AmlConversationState, runtime: Runtime[AmlConversationContext],
) -> AmlConversationState:
    command = state["command"]
    draft_run_id = state["draft_run_id"]
    note = command.fields.get("复核意见", "")
    if not draft_run_id:
        raise invalid("当前草稿不存在")
    if command.action == "return":
        phase, action = "needs_materials", "退回补查"
        reply = returned_report(draft_run_id, note)
    else:
        read_reply = runtime.context.resources.read_completed_reply
        if read_reply is None:
            raise AppError("STORAGE_UNAVAILABLE", "无法读取已归档草稿", 503)
        draft = await read_reply(draft_run_id)
        phase, action = "finalized", "确认定稿"
        reply = finalize_report(draft, draft_run_id, note)
    turn = runtime.context.turn
    logger.info(
        "反洗钱人工复核决定 | 动作=%s | 会话 ID=%s | 草稿运行 ID=%s | 运行 ID=%s%s",
        action, turn.session_id, draft_run_id, turn.run_id, request_log_suffix(),
    )
    return {"phase": phase, "draft_run_id": None, "reply": reply}


def finish_turn(
    state: AmlConversationState, runtime: Runtime[AmlConversationContext],
) -> AmlConversationState:
    if not state.get("reply"):
        raise AppError("AGENT_OUTPUT_INVALID", "反洗钱会话没有生成答复", 502)
    return {"last_completed_run_id": runtime.context.turn.run_id}


def _next_node(state: AmlConversationState) -> str:
    if state.get("selection") is not None:
        return "investigate_turn"
    if state.get("command") is not None:
        return "apply_review"
    return "finish_turn"


def build_aml_conversation_graph(
    assessment_graph: CompiledStateGraph, *, checkpointer: BaseCheckpointSaver,
) -> CompiledStateGraph:
    async def investigate_turn(
        state: AmlConversationState, runtime: Runtime[AmlConversationContext],
    ) -> AmlConversationState:
        context = runtime.context
        scope = AmlScope.model_validate(state["scope"]) if state.get("scope") else None
        try:
            request = await read_selected(
                state["selection"], scope, context.resources.read_materials,
                state.get("audit_message_id"), customer_name=state.get("customer_name", ""),
            )
        except ScopeInferenceError as exc:
            return {
                "phase": "needs_materials", "draft_run_id": None,
                "reply": f"待补调查范围。{exc}。请核对姓名与流水后重新发起审核。",
            }
        result = await assessment_graph.ainvoke(
            {"request": request}, context=AmlAssessmentContext(context.model),
        )
        outcome = result.get("outcome")
        if not isinstance(outcome, AmlOutcome):
            raise AppError("AGENT_OUTPUT_INVALID", "反洗钱审核结果无效", 502)
        if outcome.verdict == "insufficient_evidence":
            return {
                "phase": "needs_materials", "draft_run_id": None,
                "scope": request.scope.model_dump(mode="json"), "reply": outcome.markdown,
            }
        run_id = context.turn.run_id
        return {
            "phase": "pending_review", "draft_run_id": run_id,
            "scope": request.scope.model_dump(mode="json"),
            "reply": f"{outcome.markdown}\n\n**草稿运行 ID** {run_id}\n\n**复核状态** 待人工复核",
        }

    graph = StateGraph(AmlConversationState, context_schema=AmlConversationContext)
    for node in (prepare_turn, investigate_turn, apply_review, finish_turn):
        graph.add_node(node)
    graph.add_edge(START, "prepare_turn")
    graph.add_conditional_edges(
        "prepare_turn", _next_node, ["investigate_turn", "apply_review", "finish_turn"],
    )
    for node in ("investigate_turn", "apply_review"):
        graph.add_edge(node, "finish_turn")
    graph.add_edge("finish_turn", END)
    return graph.compile(checkpointer=checkpointer)
