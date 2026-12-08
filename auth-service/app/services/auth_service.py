"""Shared user, RBAC, provisioning, and audit helpers."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, TypeVar

from fastapi import Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.core import http_error
from app.core.crypto import hash_password
from app.core.user_status import password_credential
from app.models import (
    AuthAuditEvent,
    AuthCredential,
    AuthRole,
    AuthRolePermission,
    AuthUser,
    AuthUserRole,
)
from app.schemas import UserOut

_U = TypeVar("_U", bound=UserOut)


def extract_client_meta(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    if settings.trust_forwarded_for and (fwd := request.headers.get("X-Forwarded-For")):
        ip = fwd.split(",")[0].strip()
    return ip, request.headers.get("User-Agent")


@lru_cache(maxsize=1)
def dummy_hash() -> str:
    return hash_password("timing-equalizer-dummy-3f9c1a")


async def record_audit_event(
    db: AsyncSession,
    event_type: str,
    status: str,
    user_id: uuid.UUID | None = None,
    request: Request | None = None,
    payload: dict[str, Any] | None = None,
) -> AuthAuditEvent:
    ip, ua = extract_client_meta(request) if request is not None else (None, None)
    trace = getattr(request.state, "trace_id", None) if request is not None else None
    entry = AuthAuditEvent(
        user_id=user_id,
        event_type=event_type,
        status=status,
        ip_address=ip,
        user_agent=ua,
        trace_id=trace if isinstance(trace, str) else None,
        payload=payload,
    )
    db.add(entry)
    await db.commit()
    return entry


async def load_user(db: AsyncSession, user_id: uuid.UUID) -> AuthUser:
    stmt = (
        select(AuthUser)
        .options(selectinload(AuthUser.credentials), selectinload(AuthUser.user_roles))
        .where(AuthUser.id == user_id)
        .execution_options(populate_existing=True)
    )
    if user := (await db.execute(stmt)).scalar_one_or_none():
        return user
    raise http_error(404, "RESOURCE_NOT_FOUND", "用户不存在")


async def ensure_unique_identity(
    db: AsyncSession, username: str, email: str | None, *, exclude_user_id: uuid.UUID | None = None
) -> None:
    conds = [func.lower(AuthUser.username) == func.lower(username)]
    if email:
        conds.append(func.lower(AuthUser.email) == func.lower(email))
    stmt = select(AuthUser).where(or_(*conds))
    if exclude_user_id is not None:
        stmt = stmt.where(AuthUser.id != exclude_user_id)
    if existing := (await db.execute(stmt)).scalar_one_or_none():
        msg = (
            "该用户名已被占用"
            if existing.username.lower() == username.lower()
            else "该邮箱已被占用"
        )
        raise http_error(409, "RESOURCE_ALREADY_EXISTS", msg)


async def get_role_permission_pairs(
    db: AsyncSession, role_ids: set[str] | list[str]
) -> list[tuple[str, str]]:
    if not role_ids:
        return []
    stmt = select(AuthRolePermission.role_id, AuthRolePermission.permission_id).where(
        AuthRolePermission.role_id.in_(role_ids)
    )
    return [(r, p) for r, p in (await db.execute(stmt)).all()]


async def get_user_roles_and_permissions(
    db: AsyncSession, user_id: uuid.UUID
) -> tuple[list[str], list[str]]:
    res = await db.execute(select(AuthUserRole.role_id).where(AuthUserRole.user_id == user_id))
    roles = list(res.scalars().all())
    return roles, sorted({p for _, p in await get_role_permission_pairs(db, roles)})


def build_user_out(
    user: AuthUser,
    roles: list[str],
    permissions: list[str],
    schema: type[_U] = UserOut,  # type: ignore[assignment]
) -> _U:
    cred = password_credential(user)
    upd = {
        "must_change_password": bool(cred and cred.must_change_password),
        "roles": roles,
        "permissions": permissions,
    }
    return schema.model_validate(user).model_copy(update=upd)


def issue_temp_password() -> tuple[str, datetime]:
    return secrets.token_urlsafe(12), datetime.now(UTC) + timedelta(
        hours=settings.temp_password_ttl_hours
    )


async def ensure_roles_exist(db: AsyncSession, role_ids: list[str]) -> None:
    found = (await db.execute(select(AuthRole.id).where(AuthRole.id.in_(role_ids)))).scalars().all()
    if missing := set(role_ids) - set(found):
        raise http_error(404, "RESOURCE_NOT_FOUND", f"角色不存在: {', '.join(sorted(missing))}")


async def provision_user(
    db: AsyncSession,
    *,
    username: str,
    email: str,
    display_name: str | None,
    roles: list[str],
    acting_user: AuthUser | None = None,
    request: Request | None = None,
) -> tuple[AuthUser, str, datetime]:
    if not roles:
        raise http_error(422, "VALIDATION_ERROR", "开户必须指定至少一个角色")
    await ensure_unique_identity(db, username, email)
    await ensure_roles_exist(db, roles)

    temp_pw, exp = issue_temp_password()
    user = AuthUser(
        id=uuid.uuid4(), username=username, email=email, display_name=display_name or username
    )
    db.add(user)
    await db.flush()
    by = acting_user.id if acting_user else None
    db.add(
        AuthCredential(
            user_id=user.id,
            password_hash=hash_password(temp_pw),
            must_change_password=True,
            temp_password_expires_at=exp,
        )
    )
    db.add_all([AuthUserRole(user_id=user.id, role_id=r, assigned_by=by) for r in roles])
    await db.commit()
    info = {
        "target_user_id": str(user.id),
        "username": user.username,
        "roles": roles,
        "temp_password_expires_at": exp.isoformat(),
    }
    await record_audit_event(db, "auth.user.provisioned", "SUCCESS", by or user.id, request, info)
    return user, temp_pw, exp
