from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..extraction.documents import extract_basic
from ..nodes.analysis import profile


class State(TypedDict, total=False):
    task: dict
    sources: dict
    evidence: list
    archive: dict


def extract(state: State):
    return {"evidence": extract_basic(state["task"])}


def collect(state: State):
    return {"archive": profile(**state["sources"])}


def build():
    g = StateGraph(State)
    g.add_node(extract)
    g.add_node(collect)
    g.add_conditional_edges(
        START, lambda s: "extract" if "task" in s else "collect", ["extract", "collect"]
    )
    for n in ("extract", "collect"):
        g.add_edge(n, END)
    return g.compile(checkpointer=False)


BASIC = build()
