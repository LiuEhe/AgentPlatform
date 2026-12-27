from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..nodes.analysis import investigate


class State(TypedDict, total=False):
    sources: dict
    output: dict


def verify(state: State):
    return {"output": investigate(**state["sources"])}


def build():
    g = StateGraph(State)
    g.add_node(verify)
    g.add_edge(START, "verify")
    g.add_edge("verify", END)
    return g.compile(checkpointer=False)


CROSS = build()
