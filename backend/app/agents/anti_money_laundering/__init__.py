"""反洗钱报告助手的平台注册入口。"""

from app.agents import AgentBuildContext
from app.agents.anti_money_laundering.adapter import AML_AGENT_ID, AmlAgent
from app.agents.anti_money_laundering.graph.conversation import build_aml_conversation_graph
from app.agents.anti_money_laundering.graph.graph import build_aml_assessment_graph
from app.core.errors import AppError
from app.runtime.agent_runtime import AgentRegistry


def register_agent(registry: AgentRegistry, context: AgentBuildContext) -> None:
    if context.checkpointer is None:
        raise AppError("AGENT_REGISTRATION_INVALID", "反洗钱会话检查点未配置", 500)
    graph = build_aml_conversation_graph(
        build_aml_assessment_graph(), checkpointer=context.checkpointer,
    )
    registry.register(
        AML_AGENT_ID,
        AmlAgent(graph, context.model, graph_config_factory=context.graph_config_factory),
    )
