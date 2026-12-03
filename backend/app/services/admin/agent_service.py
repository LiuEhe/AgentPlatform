"""后台智能体状态查询和带审计的启停操作。"""

from app.infrastructure.identity.audit_store import append_audit
from app.schemas.agent import AgentAdminView


class AdminAgentService:
    def __init__(self, store, identities, get_runtime):
        self._store = store
        self._identities = identities
        self._get_runtime = get_runtime

    def _view(self, row) -> AgentAdminView:
        runtime = self._get_runtime()
        registered = runtime.is_registered(row["agent_id"]) if runtime is not None else None
        return AgentAdminView(**row, registered=registered)

    async def list_agents(self) -> list[AgentAdminView]:
        return [self._view(row) for row in await self._store.list_agents()]

    async def update(self, actor, agent_id: str, enabled: bool) -> AgentAdminView:
        async with self._store.transaction(write=True) as tx:
            await self._identities.require_permission_in_transaction(tx, actor, "agents.manage")
            row = await self._store.lock_agent(tx, agent_id)
            if row["enabled"] != enabled:
                row = await self._store.update_enabled(tx, agent_id, enabled)
                await append_audit(
                    tx, actor, "agent.enabled.update", "agent", agent_id,
                    {"enabled": {"from": not enabled, "to": enabled}},
                )
            return self._view(row)
