"""尽职调查智能体注册入口。"""

from app.agents import AgentBuildContext
from app.agents.due_diligence.adapter import DUE_DILIGENCE_AGENT_ID, DueDiligenceAgent
from app.agents.due_diligence.graph.conversation import build_due_diligence_conversation_graph
from app.agents.due_diligence.graph.graph import build_due_diligence_graph
from app.core.errors import AppError
from app.runtime.agent_runtime import AgentRegistry


def register_agent(registry: AgentRegistry, context: AgentBuildContext) -> None:
    if context.checkpointer is None:
        raise AppError("AGENT_REGISTRATION_INVALID", "尽调会话检查点未配置", 500)
    graph = build_due_diligence_conversation_graph(
        build_due_diligence_graph(), checkpointer=context.checkpointer,
    )
    registry.register(
        DUE_DILIGENCE_AGENT_ID,
        DueDiligenceAgent(
            graph, context.model,
            graph_config_factory=context.graph_config_factory,
        ),
    )
