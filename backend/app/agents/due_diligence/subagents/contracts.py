from typing import TypedDict


class MaterialTask(TypedDict):
    material_id: str
    type_id: str
    blocks: list[dict]
    model_entries: list[tuple]


class ModuleResult(TypedDict):
    status: str
    warnings: list[str]
    missing: list[str]
