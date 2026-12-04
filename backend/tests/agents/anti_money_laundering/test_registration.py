from langgraph.checkpoint.memory import InMemorySaver

from app.agents import build_agent_registry
from app.services.client.agent_graph_service import get_agent_graph


def test_aml_registered_automatically_and_exposes_static_graph(fake_model_factory):
    registry = build_agent_registry(fake_model_factory(), checkpointer=InMemorySaver())
    for agent in (
        "anti_money_laundering", "conversation_assistant", "due_diligence", "institution_review",
    ):
        assert registry.resolve(agent)
    graph = get_agent_graph("anti_money_laundering")
    assert graph.name == "反洗钱报告助手"
    node_ids = {node.id for node in graph.nodes}
    assert {"prepare_turn", "assess_suspicion", "apply_review", "finalized"} <= node_ids
    assert all({*edge.sources, edge.target} <= node_ids for edge in graph.edges)
