"""账号与可撤销登录仓储；所有SQL经统一基类执行。"""

from uuid import uuid4

from app.core.errors import AppError
from app.infrastructure.database import BaseDatabase, DatabaseConstraintError
from app.infrastructure.identity.audit_store import append_audit, audit_page
from app.infrastructure.identity.pagination import page_cursor, read_cursor
from app.schemas.admin_access import Role, effective_permissions
from app.schemas.identity import (
    PROFILE_FIELDS,
    AdminUser,
    AdminUserProfile,
    AuthContext,
    AvatarChange,
    UserIdentity,
    UserPage,
    UserProfile,
    UserRecord,
)


def auth_required():
    return AppError("AUTH_REQUIRED", "登录已失效，请重新登录", 401)


def _identity(row):
    values = {key: row[key] for key in UserIdentity.model_fields if key != "has_avatar"}
    return UserIdentity(**values, has_avatar=row["avatar_path"] is not None)


def _profile(row):
    return UserProfile(**_identity(row).model_dump(), **{
        key: row[key] for key in ("email", "gender", "birthday", "phone_number", "address", "bio")
    })


def _admin_user(row, *, profile=False):
    identity = _profile(row) if profile else _identity(row)
    model = AdminUserProfile if profile else AdminUser
    return model(**identity.model_dump(), role_ids=row["role_ids"], source_key=row["source_key"])


def _require_permission(permissions, permission):
    if permission not in permissions:
        raise AppError("FORBIDDEN", "没有执行此管理操作的权限", 403)


LIVE = (
    "SELECT u.*,s.auth_session_id,s.csrf_token,s.expires_at FROM auth_sessions s "
    "JOIN users u ON u.user_id=s.user_id WHERE s.revoked_at IS NULL "
    "AND s.expires_at>now() AND u.status='active' "
)
ADMIN_USERS = (
    "SELECT u.*, ARRAY(SELECT ur.role_id FROM user_roles ur WHERE ur.user_id=u.user_id "
    "ORDER BY ur.role_id) AS role_ids, (SELECT di.source_key FROM directory_identities di "
    "WHERE di.user_id=u.user_id) AS source_key FROM users u "
)
ROLES = (
    "SELECT r.*, ARRAY(SELECT rp.permission FROM role_permissions rp WHERE rp.role_id=r.role_id "
    "ORDER BY rp.permission) AS permissions FROM roles r "
)


class IdentityStore(BaseDatabase):
    async def assert_bootstrap_admin(self):
        if not await self.fetchval(
            "SELECT EXISTS(SELECT 1 FROM users u JOIN user_roles ur USING(user_id) "
            "WHERE u.username='admin' AND u.status='active' AND ur.role_id='system_admin')",
        ):
            raise AppError("STORAGE_SCHEMA_INVALID", "请先显式初始化管理员账号", 503)

    async def find_user(self, username):
        row = await self.fetchrow("SELECT * FROM users WHERE username=$1", username)
        return UserRecord(_identity(row), row["password_hash"]) if row else None

    async def read_context(self, token_hash):
        async with self.transaction() as tx:
            row = await tx.fetchrow(LIVE + "AND s.token_hash=$1", token_hash)
            if row is None:
                raise auth_required()
            return await self._context(tx, row)

    async def assert_live(self, actor):
        async with self.transaction() as tx:
            return await self._live_context(tx, actor)

    async def _live_context(self, tx, actor):
        row = await tx.fetchrow(
            LIVE + "AND s.auth_session_id=$1 AND s.user_id=$2",
            actor.auth_session_id, actor.user.user_id,
        )
        if row is None:
            raise auth_required()
        return await self._context(tx, row)

    @staticmethod
    async def _permissions(tx, user_id):
        granted = await tx.fetch(
            "SELECT DISTINCT rp.permission FROM user_roles ur "
            "JOIN role_permissions rp USING(role_id) WHERE ur.user_id=$1 "
            "AND (ur.role_id='system_admin' OR rp.permission<>'roles.manage')",
            user_id,
        )
        return effective_permissions(row["permission"] for row in granted)

    async def _context(self, tx, row):
        return AuthContext(_identity(row), row["auth_session_id"], row["csrf_token"],
                           row["expires_at"], await self._permissions(tx, row["user_id"]))

    async def require_permission(self, actor, permission):
        async with self.transaction() as tx:
            await self._require_permission_in_snapshot(tx, actor, permission)

    async def _require_permission_in_snapshot(self, tx, actor, permission):
        current = await self._live_context(tx, actor)
        if current.user.must_change_password:
            raise AppError("PASSWORD_CHANGE_REQUIRED", "请先修改临时密码", 403)
        _require_permission(current.permissions, permission)

    async def require_permission_in_transaction(self, tx, actor, permission):
        # 管理写入统一先获取授权锁，再锁账号并读取最新角色，避免权限变更与受保护写入交错。
        await tx.execute("SELECT pg_advisory_xact_lock(1095782471, 2)")
        await self.lock_actor(tx, actor)
        _require_permission(await self._permissions(tx, actor.user.user_id), permission)

    async def lock_actor(self, tx, actor, *, allow_password_change=False):
        # 先锁用户，再以新read-committed语句验证登录，确保等待停用/改密后读取新状态。
        row = await tx.fetchrow("SELECT * FROM users WHERE user_id=$1 FOR UPDATE",
                                actor.user.user_id)
        if row is None or row["status"] != "active":
            raise auth_required()
        valid = await tx.fetchval(
            "SELECT EXISTS(SELECT 1 FROM auth_sessions WHERE auth_session_id=$1 "
            "AND user_id=$2 AND revoked_at IS NULL AND expires_at>now())",
            actor.auth_session_id, actor.user.user_id,
        )
        if not valid:
            raise auth_required()
        if row["must_change_password"] and not allow_password_change:
            raise AppError("PASSWORD_CHANGE_REQUIRED", "请先修改临时密码", 403)
        return _identity(row)

    @staticmethod
    def _constraint(exc):
        if exc.sqlstate == "23505" and exc.constraint_name == "users_username_key":
            raise AppError("USERNAME_EXISTS", "用户名已被使用或保留", 409) from None
        raise AppError("STORAGE_UNAVAILABLE", "账号保存失败，请稍后重试", 503) from None

    async def insert_local_user_in_transaction(
        self, tx, username, display_name, password_hash, *, temporary, status="active",
    ):
        if username == "admin":
            raise AppError("USERNAME_EXISTS", "用户名已被使用或保留", 409)
        return await tx.fetchrow(
            "INSERT INTO users(user_id,username,display_name,password_hash,status,"
            "must_change_password) VALUES($1,$2,$3,$4,$5,$6) RETURNING *",
            uuid4(), username, display_name, password_hash, status, temporary,
        )

    async def register_user(self, username, display_name, password_hash):
        try:
            async with self.transaction(write=True) as tx:
                row = await self.insert_local_user_in_transaction(
                    tx, username, display_name, password_hash, temporary=False
                )
                return _identity(row)
        except DatabaseConstraintError as exc:
            self._constraint(exc)

    async def create_user(self, actor, username, display_name, password_hash):
        try:
            async with self.transaction(write=True) as tx:
                await self.require_permission_in_transaction(tx, actor, "users.manage")
                row = await self.insert_local_user_in_transaction(
                    tx, username, display_name, password_hash, temporary=True,
                )
                await append_audit(tx, actor, "users.create", "user", row["user_id"], {
                    "after": {"username": row["username"], "status": row["status"]},
                })
                return await self._admin_user(tx, row["user_id"])
        except DatabaseConstraintError as exc:
            self._constraint(exc)

    async def issue_session(self, user_id, expected_hash, old_session_id, token_hash,
                            csrf_token, expires_at, *, replacement_hash=None):
        async with self.transaction(write=True) as tx:
            row = await tx.fetchrow("SELECT * FROM users WHERE user_id=$1 FOR UPDATE", user_id)
            if row is None or row["status"] != "active" or row["password_hash"] != expected_hash:
                raise AppError("INVALID_CREDENTIALS", "用户名或密码错误", 401)
            if old_session_id is not None:
                await tx.execute(
                    "UPDATE auth_sessions SET revoked_at=now() WHERE auth_session_id=$1 "
                    "AND revoked_at IS NULL", old_session_id,
                )
            if replacement_hash is not None:
                await tx.execute("UPDATE users SET password_hash=$1 WHERE user_id=$2",
                                 replacement_hash, user_id)
            session_id = uuid4()
            await tx.execute(
                "INSERT INTO auth_sessions(auth_session_id,user_id,token_hash,csrf_token,"
                "expires_at) "
                "VALUES($1,$2,$3,$4,$5)",
                session_id,
                user_id,
                token_hash,
                csrf_token,
                expires_at,
            )
            await tx.execute(
                "DELETE FROM auth_sessions WHERE auth_session_id IN "
                "(SELECT auth_session_id FROM auth_sessions WHERE expires_at<=now() LIMIT 100)",
            )
            return AuthContext(_identity(row), session_id, csrf_token, expires_at,
                               await self._permissions(tx, user_id))

    async def revoke_session(self, actor):
        async with self.transaction(write=True) as tx:
            await self.lock_actor(tx, actor, allow_password_change=True)
            await tx.execute("UPDATE auth_sessions SET revoked_at=now() "
                             "WHERE auth_session_id=$1", actor.auth_session_id)

    async def change_password(self, actor, expected_hash, new_hash):
        async with self.transaction(write=True) as tx:
            await self.lock_actor(tx, actor, allow_password_change=True)
            row = await tx.fetchrow("SELECT password_hash FROM users WHERE user_id=$1",
                                    actor.user.user_id)
            if row["password_hash"] != expected_hash:
                raise AppError("PASSWORD_INVALID", "当前密码已改变，请重新登录", 422)
            await tx.execute(
                "UPDATE users SET password_hash=$1,must_change_password=false,updated_at=now() "
                "WHERE user_id=$2", new_hash, actor.user.user_id,
            )
            await tx.execute("UPDATE auth_sessions SET revoked_at=now() "
                             "WHERE user_id=$1 AND revoked_at IS NULL", actor.user.user_id)

    async def _profile_row(self, tx, actor, target_user_id=None):
        if target_user_id is None:
            await self.lock_actor(tx, actor)
            return await tx.fetchrow("SELECT * FROM users WHERE user_id=$1", actor.user.user_id)
        await self._require_permission_in_snapshot(tx, actor, "users.read")
        return await self._admin_user_row(tx, target_user_id)

    async def read_profile(self, actor, *, target_user_id=None):
        async with self.transaction(write=target_user_id is None) as tx:
            row = await self._profile_row(tx, actor, target_user_id)
            return _profile(row) if target_user_id is None else _admin_user(row, profile=True)

    async def read_avatar_path(self, actor, *, target_user_id=None):
        async with self.transaction(write=target_user_id is None) as tx:
            return (await self._profile_row(tx, actor, target_user_id))["avatar_path"]

    async def update_profile(self, actor, changes):
        if not changes.keys() <= PROFILE_FIELDS:
            raise AppError("VALIDATION_ERROR", "资料字段无效", 422)
        async with self.transaction(write=True) as tx:
            await self.lock_actor(tx, actor)
            if not changes:
                return _profile(await tx.fetchrow("SELECT * FROM users WHERE user_id=$1",
                                                  actor.user.user_id))
            names = sorted(changes)
            assignments = ",".join(f"{name}=${index}" for index, name in enumerate(names, 1))
            row = await tx.fetchrow(
                f"UPDATE users SET {assignments},updated_at=now() "
                f"WHERE user_id=${len(names) + 1} RETURNING *",
                *(changes[name] for name in names), actor.user.user_id,
            )
            return _profile(row)

    async def replace_avatar(self, actor, new_path, *, state):
        async with self.transaction(write=True) as tx:
            await self.lock_actor(tx, actor)
            row = await tx.fetchrow("SELECT * FROM users WHERE user_id=$1", actor.user.user_id)
            previous = row["avatar_path"]
            if previous != new_path:
                row = await tx.fetchrow(
                    "UPDATE users SET avatar_path=$1,updated_at=now() "
                    "WHERE user_id=$2 RETURNING *", new_path, actor.user.user_id,
                )
            result = AvatarChange(_profile(row), previous)
            state.commit_started = True
        return result

    @staticmethod
    async def _admin_user_row(tx, user_id):
        row = await tx.fetchrow(ADMIN_USERS + "WHERE u.user_id=$1", user_id)
        if row is None:
            raise AppError("USER_NOT_FOUND", "用户不存在", 404)
        return row

    async def _admin_user(self, tx, user_id):
        return _admin_user(await self._admin_user_row(tx, user_id))

    async def protect_user_in_transaction(self, tx, actor, user_id):
        """检查前须按本次操作的权限进入管理写事务。"""
        row = await tx.fetchrow("SELECT * FROM users WHERE user_id=$1 FOR UPDATE", user_id)
        if row is None:
            raise AppError("USER_NOT_FOUND", "用户不存在", 404)
        if row["username"] == "admin":
            raise AppError("BUILTIN_ADMIN_PROTECTED", "内置管理员不能通过此入口修改", 409)
        if await self._permissions(tx, user_id):
            _require_permission(await self._permissions(tx, actor.user.user_id), "roles.manage")
        return row

    @staticmethod
    async def set_status_in_transaction(tx, user_id, status):
        row = await tx.fetchrow(
            "UPDATE users SET status=$1,updated_at=now() WHERE user_id=$2 RETURNING *",
            status, user_id,
        )
        if status == "disabled":
            await tx.execute("UPDATE auth_sessions SET revoked_at=now() "
                             "WHERE user_id=$1 AND revoked_at IS NULL", user_id)
        return row

    async def set_status(self, actor, target_user_id, status):
        async with self.transaction(write=True) as tx:
            await self.require_permission_in_transaction(tx, actor, "users.manage")
            previous = await self.protect_user_in_transaction(tx, actor, target_user_id)
            await self.set_status_in_transaction(tx, target_user_id, status)
            await append_audit(tx, actor, "users.status", "user", target_user_id, {
                "before": {"status": previous["status"]}, "after": {"status": status},
            })
            return await self._admin_user(tx, target_user_id)

    async def reset_password(self, actor, target_user_id, password_hash):
        async with self.transaction(write=True) as tx:
            await self.require_permission_in_transaction(tx, actor, "users.manage")
            await self.protect_user_in_transaction(tx, actor, target_user_id)
            await tx.execute(
                "UPDATE users SET password_hash=$1,must_change_password=true,updated_at=now() "
                "WHERE user_id=$2", password_hash, target_user_id,
            )
            await tx.execute("UPDATE auth_sessions SET revoked_at=now() "
                             "WHERE user_id=$1 AND revoked_at IS NULL", target_user_id)
            await append_audit(tx, actor, "users.password_reset", "user", target_user_id, {
                "after": {"must_change_password": True},
            })

    async def list_users(self, actor, *, limit=20, cursor=None, query=None, status=None,
                         source_key=None):
        stamp, last_id = read_cursor(cursor, "created_at", "user_id")
        async with self.transaction() as tx:
            await self._require_permission_in_snapshot(tx, actor, "users.read")
            rows = await tx.fetch(
                "SELECT * FROM (" + ADMIN_USERS + ") u WHERE ($1::timestamptz IS NULL "
                "OR (created_at,user_id)<($1,$2::uuid)) "
                "AND ($3::text IS NULL OR strpos(lower(username),lower($3))>0 "
                "OR strpos(lower(display_name),lower($3))>0) "
                "AND ($4::text IS NULL OR status=$4) "
                "AND ($5::text IS NULL OR source_key=$5 OR ($5='local' AND source_key IS NULL)) "
                "ORDER BY created_at DESC,user_id DESC LIMIT $6",
                stamp, last_id, query, status, source_key, limit + 1,
            )
        return UserPage([_admin_user(row) for row in rows[:limit]],
                        page_cursor(rows, limit, "created_at", "user_id"))

    async def list_roles(self, actor):
        async with self.transaction() as tx:
            await self._require_permission_in_snapshot(tx, actor, "users.read")
            rows = await tx.fetch(ROLES + "ORDER BY r.protected DESC,r.name,r.role_id")
        return [Role(**row) for row in rows]

    @staticmethod
    def _role_name_constraint(exc):
        if exc.sqlstate == "23505" and exc.constraint_name == "roles_name_key":
            raise AppError("ROLE_NAME_EXISTS", "角色名称已被使用", 409) from None
        raise AppError("STORAGE_UNAVAILABLE", "角色保存失败，请稍后重试", 503) from None

    @staticmethod
    async def _save_role_permissions(tx, role_id, permissions):
        await tx.execute("DELETE FROM role_permissions WHERE role_id=$1", role_id)
        await tx.execute(
            "INSERT INTO role_permissions(role_id,permission) "
            "SELECT $1, permission FROM unnest($2::text[]) AS permission",
            role_id, permissions,
        )

    async def create_role(self, actor, name, permissions):
        role = Role(role_id=uuid4().hex, name=name, protected=False, permissions=permissions)
        try:
            async with self.transaction(write=True) as tx:
                await self.require_permission_in_transaction(tx, actor, "roles.manage")
                await tx.execute("INSERT INTO roles(role_id,name,protected) VALUES($1,$2,false)",
                                 role.role_id, name)
                await self._save_role_permissions(tx, role.role_id, permissions)
                await append_audit(tx, actor, "roles.create", "role", role.role_id, {
                    "after": {"name": name, "permissions": permissions},
                })
        except DatabaseConstraintError as exc:
            self._role_name_constraint(exc)
        return role

    async def update_role(self, actor, role_id, changes):
        try:
            async with self.transaction(write=True) as tx:
                await self.require_permission_in_transaction(tx, actor, "roles.manage")
                row = await tx.fetchrow(ROLES + "WHERE r.role_id=$1", role_id)
                if row is None:
                    raise AppError("ROLE_NOT_FOUND", "角色不存在", 404)
                if row["protected"]:
                    raise AppError("ROLE_PROTECTED", "系统角色不能修改", 409)
                before = {"name": row["name"], "permissions": row["permissions"]}
                after = {**before, **changes}
                if after["name"] != before["name"]:
                    await tx.execute("UPDATE roles SET name=$1 WHERE role_id=$2",
                                     after["name"], role_id)
                if after["permissions"] != before["permissions"]:
                    await self._save_role_permissions(tx, role_id, after["permissions"])
                await append_audit(tx, actor, "roles.update", "role", role_id, {
                    "before": before, "after": after,
                })
                return Role(role_id=role_id, protected=False, **after)
        except DatabaseConstraintError as exc:
            self._role_name_constraint(exc)

    async def assign_user_roles(self, actor, target_user_id, role_ids):
        async with self.transaction(write=True) as tx:
            await self.require_permission_in_transaction(tx, actor, "roles.manage")
            await self.protect_user_in_transaction(tx, actor, target_user_id)
            if await tx.fetchval("SELECT count(*) FROM roles WHERE role_id=ANY($1::text[])",
                                 role_ids) != len(role_ids):
                raise AppError("ROLE_NOT_FOUND", "分配的角色不存在，请刷新角色列表", 404)
            before = await self._admin_user(tx, target_user_id)
            if before.role_ids != role_ids:
                await tx.execute("DELETE FROM user_roles WHERE user_id=$1", target_user_id)
                await tx.execute(
                    "INSERT INTO user_roles(user_id,role_id) "
                    "SELECT $1, role_id FROM unnest($2::text[]) AS role_id",
                    target_user_id, role_ids,
                )
                await tx.execute("UPDATE users SET updated_at=now() WHERE user_id=$1",
                                 target_user_id)
            await append_audit(tx, actor, "users.roles", "user", target_user_id, {
                "before": {"role_ids": before.role_ids}, "after": {"role_ids": role_ids},
            })
            return await self._admin_user(tx, target_user_id)

    async def list_audit_events(self, actor, *, limit, cursor, actor_user_id, action, target_type,
                                target_id, start=None, end=None):
        async with self.transaction() as tx:
            await self._require_permission_in_snapshot(tx, actor, "audit.read")
            return await audit_page(
                tx, limit=limit, cursor=cursor, actor_user_id=actor_user_id, action=action,
                target_type=target_type, target_id=target_id, start=start, end=end,
            )
