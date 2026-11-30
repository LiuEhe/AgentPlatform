"""有界短期记忆与现有审核分支的会话图。"""

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

from app.agents.conversation_assistant.config import ConversationAgentConfig
from app.agents.conversation_assistant.graph.edges import route_action
from app.agents.conversation_assistant.graph.state import ConversationGraphState
from app.agents.conversation_assistant.nodes.action_prepare import create_action_node
from app.agents.conversation_assistant.nodes.child_invoke import create_child_invoke_node
from app.agents.conversation_assistant.nodes.context_prepare import prepare_context
from app.agents.conversation_assistant.nodes.intent_recognize import classify_intent
from app.agents.conversation_assistant.nodes.material_prepare import prepare_materials_node
from app.agents.conversation_assistant.nodes.memory_summarize import summarize_memory
from app.agents.conversation_assistant.nodes.replies import clarification_reply, generate_reply
from app.agents.conversation_assistant.nodes.result_assemble import assemble_result
from app.agents.conversation_assistant.schemas import ConversationExecutionContext
from app.agents.conversation_assistant.tools.institution_review import review_capabilities
from app.runtime.agent_runtime import AgentInvoker


def build_conversation_graph(
    model: BaseChatModel, invoke_agent: AgentInvoker, *,
    config: ConversationAgentConfig, checkpointer: BaseCheckpointSaver,
) -> CompiledStateGraph:
    capabilities = review_capabilities(config)

    async def summarize(
        state: ConversationGraphState, runtime: Runtime[ConversationExecutionContext]
    ):
        return await summarize_memory(model, state, runtime.context, config=config)

    async def context(
        state: ConversationGraphState, runtime: Runtime[ConversationExecutionContext]
    ):
        return {"model_context": await prepare_context(state, runtime.context, capabilities)}

    async def recognize(state: ConversationGraphState):
        return {"decision": await classify_intent(model, state["model_context"])}

    async def reply(state: ConversationGraphState):
        return {"reply": await generate_reply(model, state["model_context"])}

    graph = StateGraph(ConversationGraphState, context_schema=ConversationExecutionContext)
    for name, node in (
        ("prepare_materials", prepare_materials_node),
        ("summarize_memory", summarize),
        ("prepare_context", context),
        ("recognize_intent", recognize),
        ("prepare_action", create_action_node(config)),
        ("reply_chat", reply),
        (
            "reply_clarification",
            lambda state: {"reply": clarification_reply(state["prepared_action"])},
        ),
        ("invoke_child_agent", create_child_invoke_node(invoke_agent)),
        ("assemble_result", assemble_result),
    ):
        graph.add_node(name, node)
    sequence = [
        "summarize_memory",
        "prepare_context",
        "recognize_intent",
        "prepare_action",
    ]
    graph.add_edge(START, "prepare_materials")
    graph.add_edge("prepare_materials", "summarize_memory")
    for source, target in zip(sequence, sequence[1:], strict=False):
        graph.add_edge(source, target)
    branches = ["reply_chat", "reply_clarification", "invoke_child_agent"]
    graph.add_conditional_edges("prepare_action", route_action, branches)
    for branch in branches:
        graph.add_edge(branch, "assemble_result")
    graph.add_edge("assemble_result", END)
    return graph.compile(checkpointer=checkpointer)
