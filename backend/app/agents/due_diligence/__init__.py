"""尽职调查智能体注册入口。"""

from app.agents import AgentBuildContext
from app.agents.due_diligence.adapter import DueDiligenceAgent
from app.agents.due_diligence.graph.credit_workflow import build_credit_workflow
from app.core.errors import AppError
from app.runtime.agent_runtime import AgentRegistry
from app.schemas.due_diligence import AGENT_ID


def register_agent(registry: AgentRegistry, context: AgentBuildContext) -> None:
    if context.checkpointer is None:
        raise AppError("AGENT_REGISTRATION_INVALID", "尽调会话检查点未配置", 500)
    graph = build_credit_workflow(context.checkpointer)
    registry.register(
        AGENT_ID,
        DueDiligenceAgent(graph, context.model),
    )
