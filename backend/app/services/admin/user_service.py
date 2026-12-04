"""后台账号管理和目标用户资料查询。"""

import logging

logger = logging.getLogger(__name__)


class AdminUserService:
    def __init__(self, store, passwords):
        self.store, self.passwords = store, passwords

    async def read_profile(self, actor, target_user_id):
        return await self.store.read_profile(actor, target_user_id=target_user_id)

    async def create_user(self, actor, username, display_name, temporary_password):
        user = await self.store.create_user(
            actor, username, display_name, await self.passwords.hash(temporary_password),
        )
        logger.info("管理员已创建用户 | 管理员 ID=%s | 用户 ID=%s",
                    actor.user.user_id, user.user_id)
        return user

    async def set_status(self, actor, target_user_id, status):
        user = await self.store.set_status(actor, target_user_id, status)
        logger.info("管理员已更新账号状态 | 管理员 ID=%s | 用户 ID=%s | 状态=%s",
                    actor.user.user_id, target_user_id, status)
        return user

    async def reset_password(self, actor, target_user_id, temporary_password):
        await self.store.reset_password(
            actor, target_user_id, await self.passwords.hash(temporary_password),
        )
        logger.info("管理员已重置密码 | 管理员 ID=%s | 用户 ID=%s",
                    actor.user.user_id, target_user_id)

    async def list_users(self, actor, *, limit=20, cursor=None, query=None, status=None,
                         source_key=None):
        return await self.store.list_users(actor, limit=limit, cursor=cursor, query=query,
                                           status=status, source_key=source_key)
