"""浏览器可选择的模型目录。"""

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(tags=["models"])


class ModelView(BaseModel):
    id: str
    label: str
    review: bool


class ModelDirectoryView(BaseModel):
    default_model_id: str | None
    models: list[ModelView]


@router.get("/models")
async def list_models(request: Request) -> ModelDirectoryView:
    options = (
        request.app.state.settings.model_options() if request.app.state.agent_runtime else []
    )
    return ModelDirectoryView(
        default_model_id=options[0].id if options else None,
        models=[
            ModelView(id=entry.id, label=entry.label, review=entry.review) for entry in options
        ],
    )
