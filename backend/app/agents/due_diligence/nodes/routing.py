from app.agents.due_diligence.subagents.finance.schemas import TYPES

OWNERS = dict.fromkeys(TYPES, "finance")


def professional_route(type_id):
    return OWNERS.get(type_id, "general")
