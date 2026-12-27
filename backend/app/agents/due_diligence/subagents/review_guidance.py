"""模型仅对现有核实问题排序。只传标签与状态，不传业务原件、姓名、金额或人工意见。"""

import json

from pydantic import BaseModel, ConfigDict, Field

from ..nodes.disclosure import call_material_model


class ReviewPriorities(BaseModel):
    model_config = ConfigDict(extra="forbid")
    references: list[str] = Field(max_length=3)


INSTRUCTION = (
    "请从待核实事项中选择需要优先调查的项目，按影响从高到低只返回原始引用编号。"
    "不得补写事实、金额、审批结论或风险评级。"
)


async def guide(result, context):
    if context.model is None:
        return
    basic = result["modules"]["basic_diligence"]
    validation = result["modules"]["cross_validation"]
    candidates = {}
    for row in result["basic_details"]["fields"]:
        if row["conflict"] and row["review"] != "已核实":
            candidates[row["id"]] = (basic, "请核对" + row["label"] + "的原件日期和变更依据。")
    for row in result["validation_items"]:
        if (
            row["status"] in ("存在差异", "不可比", "待核实")
            and row["review"] in ("未复核", "已失效")
            and row["code"][0] not in "AD"
        ):
            candidates[row["id"]] = (
                validation,
                row["title"] + "（" + row["status"] + "）" + row["advice"] + "。",
            )
    if not candidates:
        return
    options = {ref: text for ref, (_, text) in list(candidates.items())[:40]}
    try:
        async with context.model_slots:
            answer = await call_material_model(
                context.model,
                ReviewPriorities,
                INSTRUCTION,
                json.dumps(options, ensure_ascii=False),
            )
        refs = ReviewPriorities.model_validate(answer).references
        if not set(refs) <= options.keys():
            return
        for module in (basic, validation):
            selected = [options[ref] for ref in dict.fromkeys(refs) if candidates[ref][0] is module]
            if selected:
                module["evaluation"] = "建议优先核实　" + "".join(selected)
    except Exception:
        for module, _ in candidates.values():
            module["evaluation"] = "优先级建议暂不可用，可继续按原件核实。"
