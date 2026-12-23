from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ...contracts import MaterialTask
from ..extraction.statements import extract_bank
from ..nodes.analysis import reconcile, summarize


class BankState(TypedDict, total=False):
    task: MaterialTask
    evidence: list[dict]
    sources: dict
    reconciled: dict
    flow: dict


def extract(state: BankState):
    return {"evidence": extract_bank(state["task"])}


def check(state: BankState):
    return {"reconciled": reconcile(**state["sources"])}


def aggregate(state: BankState):
    return {"flow": summarize(**state["reconciled"])}


def build_bank_graph():
    graph = StateGraph(BankState)
    graph.add_node(extract)
    graph.add_node(check)
    graph.add_node(aggregate)
    graph.add_conditional_edges(
        START, lambda s: "extract" if "task" in s else "check", ["extract", "check"]
    )
    graph.add_edge("extract", END)
    graph.add_edge("check", "aggregate")
    graph.add_edge("aggregate", END)
    return graph.compile(checkpointer=False)
