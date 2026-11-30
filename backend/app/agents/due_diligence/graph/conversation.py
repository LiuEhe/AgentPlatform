"""接收尽调会话输入、处理补参并生成本轮答复。"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

from app.agents.due_diligence.graph.state import (
    DueDiligenceContext,
    DueDiligenceConversationContext,
    DueDiligenceConversationState,
)
from app.agents.due_diligence.schemas import (
    DueDiligenceAction,
    DueDiligenceClarification,
    DueDiligenceReport,
    PendingDueDiligence,
)
from app.agents.due_diligence.turn_inputs import (
    due_diligence_command,
    load_due_diligence_input,
    prepare_due_diligence,
)
from app.core.errors import AppError


def build_due_diligence_conversation_graph(
    report_graph: CompiledStateGraph, *, checkpointer: BaseCheckpointSaver,
) -> CompiledStateGraph:
    async def prepare(
        state: DueDiligenceConversationState, runtime: Runtime[DueDiligenceConversationContext],
    ) -> DueDiligenceConversationState:
        turn = runtime.context.turn
        saved = state.get("pending_scope")
        pending = PendingDueDiligence.model_validate(saved) if saved else None
        if due_diligence_command(turn.message.content):
            action = await prepare_due_diligence(
                runtime.context.model, turn.message, turn.material_catalog, pending,
            )
        else:
            action = DueDiligenceAction(
                pending=pending,
                question="请用「发起尽调」开始调查，或用「补充尽调」继续提供待确认信息。",
            )
        return {"action": action}

    async def investigate(
        state: DueDiligenceConversationState, runtime: Runtime[DueDiligenceConversationContext],
    ) -> DueDiligenceConversationState:
        prepared = state["action"].prepared
        if prepared is None:
            raise AppError("INVALID_AGENT_ACTION", "缺少已确认的尽调范围", 422)
        request = await load_due_diligence_input(prepared, runtime.context.read_materials)
        result = await report_graph.ainvoke(
            {"request": request}, context=DueDiligenceContext(runtime.context.model),
        )
        outcome = result.get("outcome")
        if not isinstance(outcome, (DueDiligenceClarification, DueDiligenceReport)):
            raise AppError("AGENT_OUTPUT_INVALID", "尽调未生成报告或补参提示", 502)
        return {"outcome": outcome}

    def finish(
        state: DueDiligenceConversationState, runtime: Runtime[DueDiligenceConversationContext],
    ) -> DueDiligenceConversationState:
        action = state["action"]
        pending = action.pending
        outcome = state.get("outcome")
        if isinstance(outcome, DueDiligenceReport):
            reply = outcome.markdown
            pending = None
        elif isinstance(outcome, DueDiligenceClarification):
            reply = outcome.question
        else:
            reply = action.question
        if not reply:
            raise AppError("AGENT_OUTPUT_INVALID", "尽调未生成答复", 502)
        return {
            "reply": reply,
            "pending_scope": pending.model_dump(mode="json") if pending else None,
            "last_completed_run_id": runtime.context.turn.run_id,
        }

    graph = StateGraph(
        DueDiligenceConversationState, context_schema=DueDiligenceConversationContext,
    )
    graph.add_node("prepare", prepare)
    graph.add_node("investigate", investigate)
    graph.add_node("finish", finish)
    graph.add_edge(START, "prepare")
    graph.add_conditional_edges(
        "prepare",
        lambda state: "investigate" if state["action"].prepared else "finish",
        ["investigate", "finish"],
    )
    graph.add_edge("investigate", "finish")
    graph.add_edge("finish", END)
    return graph.compile(checkpointer=checkpointer)
