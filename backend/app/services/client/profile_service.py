"""本人资料查询与差量修改。"""


class ProfileService:
    def __init__(self, store):
        self.store = store

    async def read_profile(self, actor):
        return await self.store.read_profile(actor)

    async def update_profile(self, actor, changes):
        return await self.store.update_profile(actor, changes.model_dump(exclude_unset=True))
