from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from ..extraction.statements import extract_statements
from ..nodes.analysis import recalculate_finance
from ..nodes.narrative import interpret
from .state import FinanceState


def extract(state: FinanceState):
    return {"evidence": extract_statements(state["task"])}


def calculate(state: FinanceState):
    return {"finance": recalculate_finance(**state["sources"])}


async def explain(state: FinanceState, runtime: Runtime):
    await interpret(state["finance"], runtime.context)
    return {"finance": state["finance"]}


def build_finance_graph():
    graph = StateGraph(FinanceState)
    graph.add_node(extract)
    graph.add_node(calculate)
    graph.add_node(explain)
    graph.add_conditional_edges(
        START, lambda state: "extract" if "task" in state else "calculate", ["extract", "calculate"]
    )
    graph.add_edge("extract", END)
    graph.add_edge("calculate", "explain")
    graph.add_edge("explain", END)
    return graph.compile(checkpointer=False)
