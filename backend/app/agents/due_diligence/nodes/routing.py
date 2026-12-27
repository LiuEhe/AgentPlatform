from app.agents.due_diligence.subagents.business.schemas import TYPES as BUSINESS_TYPES
from app.agents.due_diligence.subagents.finance.schemas import TYPES
from app.agents.due_diligence.subagents.tax.schemas import TYPES as TAX_TYPES

from ..subagents.basic_diligence.schemas import TYPES as BASIC_TYPES

OWNERS = (
    dict.fromkeys(BASIC_TYPES, "basic_diligence")
    | dict.fromkeys(BUSINESS_TYPES, "business")
    | dict.fromkeys(TYPES, "finance")
    | dict.fromkeys(TAX_TYPES, "tax")
    | {"M11": "bank_flow", "M21": "credit_report", "M32": "credit_report"}
)


def professional_route(type_id):
    return OWNERS.get(type_id, "general")
