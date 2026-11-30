"""编译单轮尽调的主体、取证和归档输出流程。"""

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.due_diligence.graph.state import DueDiligenceContext, DueDiligenceState
from app.agents.due_diligence.nodes.checks import check_financials
from app.agents.due_diligence.nodes.evidence import verify_evidence
from app.agents.due_diligence.nodes.materials import register_materials, screen_materials
from app.agents.due_diligence.nodes.report import assemble_report


def build_due_diligence_graph() -> CompiledStateGraph:
    graph = StateGraph(DueDiligenceState, context_schema=DueDiligenceContext)
    for node in (
        register_materials,
        screen_materials,
        check_financials,
        verify_evidence,
        assemble_report,
    ):
        graph.add_node(node)
    graph.add_edge(START, "register_materials")
    graph.add_edge("register_materials", "screen_materials")
    graph.add_conditional_edges(
        "screen_materials",
        lambda state: END if state.get("outcome") else "check_financials",
        [END, "check_financials"],
    )
    graph.add_edge("check_financials", "verify_evidence")
    graph.add_edge("verify_evidence", "assemble_report")
    graph.add_edge("assemble_report", END)
    return graph.compile(checkpointer=False)
