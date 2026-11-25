"""只在动作门控通过后取完整材料调用子智能体。"""

from collections.abc import Awaitable, Callable

from langgraph.runtime import Runtime

from app.agents.conversation_assistant.graph.state import ConversationGraphState
from app.agents.conversation_assistant.schemas import ConversationExecutionContext
from app.agents.conversation_assistant.tools.institution_review import invoke_review
from app.core.errors import AppError
from app.runtime.agent_runtime import AgentInvoker


def create_child_invoke_node(
    invoke_agent: AgentInvoker,
) -> Callable[
    [ConversationGraphState, Runtime[ConversationExecutionContext]],
    Awaitable[ConversationGraphState],
]:
    async def invoke(
        state: ConversationGraphState, runtime: Runtime[ConversationExecutionContext],
    ) -> ConversationGraphState:
        prepared = state["prepared_action"].review
        if prepared is None:
            raise AppError("INVALID_AGENT_ACTION", "缺少已验证的子调用参数", 422)
        context = runtime.context
        result = await invoke_review(
            invoke_agent, prepared, context.read_materials, model_id=context.model_id,
        )
        return {"child_call": result}

    return invoke
