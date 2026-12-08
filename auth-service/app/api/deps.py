"""Session-authenticated dependencies for auth-service endpoints."""

from __future__ import annotations

import hmac
import uuid
from typing import Annotated, Any

from fastapi import Cookie, Depends, Header, Request
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import http_error
from app.core.database import get_db
from app.core.redis import get_redis
from app.core.user_status import LOGINABLE, password_credential
from app.models import AuthUser
from app.services.auth_service import get_role_permission_pairs
from app.services.session_service import SessionService

DbDep = Annotated[AsyncSession, Depends(get_db)]
RedisDep = Annotated[Redis, Depends(get_redis)]
SessionCookie = Annotated[str | None, Cookie(alias="stockbot_session")]
CsrfHeader = Annotated[str | None, Header(alias="X-CSRF-Token")]
PASSWORD_CHANGE_ALLOWLIST = frozenset(
    {"/auth/change-password", "/auth/logout", "/auth/csrf", "/auth/session", "/auth/me"}
)


async def get_session_user(
    request: Request, db: DbDep, redis: RedisDep, sid: SessionCookie = None
) -> AuthUser:
    if not sid:
        raise http_error(401, "AUTH_UNAUTHORIZED", "未登录或会话已过期")
    data = await SessionService(redis).get_session(sid, extend_ttl=True)
    if not data or not data.get("user_id"):
        raise http_error(401, "AUTH_UNAUTHORIZED", "未登录或会话已过期")

    stmt = (
        select(AuthUser)
        .options(selectinload(AuthUser.credentials), selectinload(AuthUser.user_roles))
        .where(AuthUser.id == uuid.UUID(data["user_id"]))
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if not user or user.status not in LOGINABLE:
        raise http_error(401, "AUTH_UNAUTHORIZED", "未登录或会话已过期")

    cred = password_credential(user)
    if cred and cred.must_change_password and request.url.path not in PASSWORD_CHANGE_ALLOWLIST:
        raise http_error(403, "AUTH_PASSWORD_CHANGE_REQUIRED", "首次登录需修改临时密码")
    return user


SessionUserDep = Annotated[AuthUser, Depends(get_session_user)]


def require_permission(*permissions: str) -> Any:
    async def _guard(user: SessionUserDep, db: DbDep) -> AuthUser:
        if user.is_superuser:
            return user
        rids = [u.role_id for u in user.user_roles]
        granted = {p for _, p in await get_role_permission_pairs(db, rids)}
        if not any(p in granted for p in permissions):
            raise http_error(403, "AUTH_FORBIDDEN", "权限不足")
        return user

    return Depends(_guard)


async def verify_session_csrf(
    request: Request, redis: RedisDep, sid: SessionCookie = None, csrf: CsrfHeader = None
) -> None:
    if not sid:
        raise http_error(403, "AUTH_CSRF_FAILED", "CSRF 校验失败")
    data = await SessionService(redis).get_session(sid, extend_ttl=False)
    bound = (data or {}).get("csrf_token", "")
    if not bound or not csrf or not hmac.compare_digest(bound, csrf):
        raise http_error(403, "AUTH_CSRF_FAILED", "CSRF 校验失败")
