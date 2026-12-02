"""编译单轮反洗钱研判。"""

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.anti_money_laundering.graph.state import AmlAssessmentContext, AmlAssessmentState
from app.agents.anti_money_laundering.nodes.extract import extract_and_reconcile
from app.agents.anti_money_laundering.nodes.report import compose_outcome
from app.agents.anti_money_laundering.nodes.review import assess_suspicion, verify_evidence


def build_aml_assessment_graph() -> CompiledStateGraph:
    graph = StateGraph(AmlAssessmentState, context_schema=AmlAssessmentContext)
    for node in (extract_and_reconcile, verify_evidence, assess_suspicion, compose_outcome):
        graph.add_node(node)
    graph.add_edge(START, "extract_and_reconcile")
    graph.add_edge("extract_and_reconcile", "verify_evidence")
    graph.add_conditional_edges(
        "verify_evidence",
        lambda state: "compose_outcome" if state["ledger"].issues or state["gaps"]
        else "assess_suspicion",
        ["compose_outcome", "assess_suspicion"],
    )
    graph.add_edge("assess_suspicion", "compose_outcome")
    graph.add_edge("compose_outcome", END)
    return graph.compile(checkpointer=False)
