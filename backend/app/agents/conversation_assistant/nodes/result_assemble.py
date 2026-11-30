"""组装单轮结果和需要保留的会话状态。"""

from langchain_core.messages import AIMessage
from langgraph.runtime import Runtime

from app.agents.conversation_assistant.config import AGENT_RESULT_EXCERPT_CHARS
from app.agents.conversation_assistant.graph.state import ConversationGraphState
from app.agents.conversation_assistant.schemas import AssembledReply, ConversationExecutionContext


def assemble_result(
    state: ConversationGraphState, runtime: Runtime[ConversationExecutionContext],
) -> ConversationGraphState:
    turn = runtime.context.turn
    child_call = state.get("child_call")
    reply = "制度审核助手已完成，结果如下。" if child_call else state.get("reply")
    result = AssembledReply(
        reply=reply, child_call=child_call,
    )
    metadata: dict[str, object] = {
        "sequence": turn.assistant_sequence,
        "run_id": turn.run_id,
        "document_ids": [],
    }
    if child_call:
        output = child_call.output
        metadata.update(
            agent_result=output[:AGENT_RESULT_EXCERPT_CHARS],
            agent_result_truncated=len(output) > AGENT_RESULT_EXCERPT_CHARS,
        )
    pending = state["prepared_action"].pending_review
    return {
        "result": result,
        "pending_review": pending.model_dump(mode="json") if pending else None,
        "messages": [AIMessage(
            id=turn.assistant_message_id, content=result.reply, additional_kwargs=metadata,
        )],
        "last_completed_run_id": turn.run_id,
    }
