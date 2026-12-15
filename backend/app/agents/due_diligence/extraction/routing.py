"""Page images live only for the duration of recognition."""

from pydantic import BaseModel, Field

from app.agents.due_diligence.nodes.disclosure import call_material_model
from app.agents.due_diligence.prompts import VISION


class PageReading(BaseModel):
    text: str = Field(min_length=1, max_length=14000)
    incomplete: bool


async def read_images(blocks, context):
    chars = sum(len(b["text"]) for b in blocks)
    for block in blocks:
        image = block.pop("image", None)
        if not image:
            continue
        block.update(method="vision", quality="partial", text="图像识别未完成，需核对原件")
        if not context.resources.diligence_vision:
            continue
        payload = [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image}},
        ]
        try:
            async with context.model_slots:
                response = await call_material_model(context.model, PageReading, VISION, payload)
            result = PageReading.model_validate(response)
        except Exception:
            continue
        chars += len(result.text)
        if chars > 500000 or result.incomplete or not result.text.strip():
            continue
        block.update(text=result.text, quality="vision")
