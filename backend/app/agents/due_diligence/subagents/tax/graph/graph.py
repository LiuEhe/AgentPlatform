from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from ...contracts import MaterialTask
from ..extraction.documents import extract_tax
from ..nodes.analysis import recalculate_tax
from ..nodes.narrative import interpret


class TaxState(TypedDict, total=False):
    task: MaterialTask
    sources: dict
    evidence: list[dict]
    tax: dict
    update_ai: bool


def extract(state: TaxState):
    return {"evidence": extract_tax(state["task"])}


def calculate(state: TaxState):
    return {"tax": recalculate_tax(**state["sources"])}


async def explain(state: TaxState, runtime: Runtime):
    if state.get("update_ai"):
        await interpret(state["tax"], runtime.context)
    return {"tax": state["tax"]}


def build_tax_graph():
    graph = StateGraph(TaxState)
    graph.add_node(extract)
    graph.add_node(calculate)
    graph.add_node(explain)
    graph.add_conditional_edges(
        START, lambda s: "extract" if "task" in s else "calculate", ["extract", "calculate"]
    )
    graph.add_edge("extract", END)
    graph.add_edge("calculate", "explain")
    graph.add_edge("explain", END)
    return graph.compile(checkpointer=False)
