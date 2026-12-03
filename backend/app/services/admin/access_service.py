"""管理角色及审计的应用入口。"""


class AdminAccessService:
    def __init__(self, identities):
        self.identities = identities

    async def list_roles(self, actor):
        return await self.identities.list_roles(actor)

    async def create_role(self, actor, data):
        return await self.identities.create_role(actor, data.name, data.permissions)

    async def update_role(self, actor, role_id, data):
        return await self.identities.update_role(
            actor, role_id, data.model_dump(exclude_unset=True),
        )

    async def assign_user_roles(self, actor, target_user_id, role_ids):
        return await self.identities.assign_user_roles(actor, target_user_id, role_ids)

    async def list_audit_events(self, actor, **filters):
        return await self.identities.list_audit_events(actor, **filters)
