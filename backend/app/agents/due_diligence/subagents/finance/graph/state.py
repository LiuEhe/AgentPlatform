from typing import TypedDict

from ...contracts import MaterialTask
from ..nodes.analysis import FinanceResult


class FinanceState(TypedDict, total=False):
    task: MaterialTask
    sources: dict
    evidence: list[dict]
    finance: FinanceResult
