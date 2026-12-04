"""Application use case for retrieving a static agent graph description."""

from app.agents.anti_money_laundering.adapter import AML_AGENT_ID, AML_AGENT_NAME
from app.agents.anti_money_laundering.graph.edges import AML_EDGE_SPECS, AML_NODE_SPECS
from app.agents.institution_review.adapter import INSTITUTION_REVIEW_AGENT_ID
from app.agents.institution_review.graph.edges import (
    REVIEW_GRAPH_EDGE_SPECS,
    REVIEW_GRAPH_NODE_SPECS,
)
from app.core.errors import AppError
from app.schemas.agent_graph import AgentGraphEdge, AgentGraphNode, AgentGraphResponse

INSTITUTION_REVIEW_AGENT_NAME = "制度审核助手"
GRAPHS = {
    INSTITUTION_REVIEW_AGENT_ID: (
        INSTITUTION_REVIEW_AGENT_NAME, REVIEW_GRAPH_NODE_SPECS, REVIEW_GRAPH_EDGE_SPECS,
    ),
    AML_AGENT_ID: (AML_AGENT_NAME, AML_NODE_SPECS, AML_EDGE_SPECS),
}


def get_agent_graph(agent_id: str) -> AgentGraphResponse:
    """Return static graph metadata for a registered agent ID."""
    graph = GRAPHS.get(agent_id)
    if graph is None:
        raise AppError("AGENT_GRAPH_NOT_FOUND", "未找到该智能体的流程图", 404)
    name, nodes, edges = graph
    return AgentGraphResponse(
        agent_id=agent_id,
        name=name,
        nodes=[
            AgentGraphNode(id=node_id, label=label)
            for node_id, label in nodes
        ],
        edges=[
            AgentGraphEdge(sources=list(sources), target=target)
            for sources, target in edges
        ],
    )
