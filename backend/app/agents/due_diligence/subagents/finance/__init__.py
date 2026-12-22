"""尽调内部专业模块。"""

from .nodes.analysis import recalculate_finance


def build_finance_graph():
    from .graph.graph import build_finance_graph as build

    return build()


__all__ = ["build_finance_graph", "recalculate_finance"]
