from fastapi import APIRouter

from app.api.admin.access import router as access_router
from app.api.admin.agents import router as agents_router
from app.api.admin.monitoring import router as monitoring_router
from app.api.admin.sync import router as sync_router
from app.api.admin.users import router as users_router

router = APIRouter(prefix="/admin")
router.include_router(users_router)
router.include_router(access_router)
router.include_router(agents_router)
router.include_router(monitoring_router)
router.include_router(sync_router)
