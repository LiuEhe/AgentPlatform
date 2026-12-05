from fastapi import APIRouter

from app.api.client.agents import router as agents_router
from app.api.client.conversations import router as conversations_router
from app.api.client.document_exports import router as document_exports_router
from app.api.client.due_diligence import router as due_diligence_router
from app.api.client.models import router as models_router
from app.api.client.reviews import router as reviews_router
from app.api.client.users import router as users_router

router = APIRouter()
router.include_router(users_router)
router.include_router(agents_router)
router.include_router(models_router)
router.include_router(reviews_router)
router.include_router(document_exports_router)
router.include_router(conversations_router)
router.include_router(due_diligence_router)
