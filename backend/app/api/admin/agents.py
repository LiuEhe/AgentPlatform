"""后台智能体目录和启停 API。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request

from app.api.admin.permissions import require_permission
from app.core.errors import AppError
from app.schemas.agent import AgentAdminView, AgentUpdate
from app.schemas.identity import AuthContext

router = APIRouter(tags=["admin-agents"])


def _service(request: Request):
    service = getattr(request.app.state, "agent_admin_service", None)
    if service is None:
        raise AppError("SERVICE_NOT_READY", "智能体管理尚未就绪", 503)
    return service


@router.get("/agents", dependencies=[Depends(require_permission("agents.read"))])
async def list_agents(request: Request) -> list[AgentAdminView]:
    return await _service(request).list_agents()


@router.patch("/agents/{agent_id}")
async def update_agent(
    request: Request,
    agent_id: Annotated[str, Path(pattern=r"^[a-z][a-z0-9_]{0,63}$")],
    update: AgentUpdate,
    actor: Annotated[AuthContext, Depends(require_permission("agents.manage"))],
) -> AgentAdminView:
    return await _service(request).update(actor, agent_id, update.enabled)
