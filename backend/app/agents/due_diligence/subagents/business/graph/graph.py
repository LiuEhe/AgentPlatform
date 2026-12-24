from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..extraction.documents import extract_business
from ..nodes.analysis import collect, summarize


class BusinessState(TypedDict, total=False):
    task: dict
    evidence: list[dict]
    sources: dict
    registers: dict
    business: dict


def extract(state: BusinessState):
    return {"evidence": extract_business(state["task"])}


def registers_node(state: BusinessState):
    return {"registers": collect(**state["sources"])}


def verify(state: BusinessState):
    return {"business": summarize(**state["registers"])}


def build_business_graph():
    graph = StateGraph(BusinessState)
    graph.add_node(extract)
    graph.add_node(registers_node)
    graph.add_node(verify)
    graph.add_conditional_edges(
        START,
        lambda s: "extract" if "task" in s else "registers_node",
        ["extract", "registers_node"],
    )
    graph.add_edge("extract", END)
    graph.add_edge("registers_node", "verify")
    graph.add_edge("verify", END)
    return graph.compile(checkpointer=False)
