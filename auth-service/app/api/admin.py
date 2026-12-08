"""Admin console API (ADR 0010)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app import schemas as sc
from app.api.deps import DbDep, RedisDep, SessionUserDep, require_permission, verify_session_csrf
from app.core import http_error
from app.core.crypto import hash_password
from app.core.user_status import password_credential
from app.models import AuthAuditEvent, AuthCredential, AuthRole, AuthUser, AuthUserRole
from app.services import auth_service as svc
from app.services.session_service import SessionService

router = APIRouter(prefix="/auth/admin", tags=["Admin"])
CSRF = Depends(verify_session_csrf)
_MANAGE, _ROLES, _AUDIT = (
    require_permission("users:manage"),
    require_permission("roles:manage"),
    require_permission("audit:read"),
)
_audit = svc.record_audit_event

# (method, path, required permission, state-changing?) — mirrored by test_api_admin.py.
ADMIN_ROUTES: list[tuple[str, str, str, bool]] = [
    ("GET", "/auth/admin/users", "users:manage", False),
    ("GET", "/auth/admin/users/{user_id}", "users:manage", False),
    ("POST", "/auth/admin/users", "users:manage", True),
    ("POST", "/auth/admin/users/{user_id}/suspend", "users:manage", True),
    ("POST", "/auth/admin/users/{user_id}/reactivate", "users:manage", True),
    ("PUT", "/auth/admin/users/{user_id}/roles", "roles:manage", True),
    ("POST", "/auth/admin/users/{user_id}/reset-password", "users:manage", True),
    ("GET", "/auth/admin/roles", "users:manage", False),
    ("GET", "/auth/admin/audit", "audit:read", False),
]


async def _perms_by_role(db: AsyncSession, role_ids: set[str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for rid, pid in await svc.get_role_permission_pairs(db, role_ids):
        grouped.setdefault(rid, []).append(pid)
    return grouped


def _to_admin_out(user: AuthUser, by_role: dict[str, list[str]]) -> sc.AdminUserOut:
    roles = sorted(ur.role_id for ur in user.user_roles)
    return svc.build_user_out(
        user, roles, sorted({p for r in roles for p in by_role.get(r, [])}), sc.AdminUserOut
    )


async def _detail(db: AsyncSession, user_id: uuid.UUID) -> sc.AdminUserOut:
    user = await svc.load_user(db, user_id)
    return _to_admin_out(user, await _perms_by_role(db, {ur.role_id for ur in user.user_roles}))


def _not_self(acting: AuthUser, target: AuthUser) -> None:
    if acting.id == target.id:
        raise http_error(409, "INVALID_OPERATION", "不能对自己执行该操作")


async def _paginate(
    db: AsyncSession, model: Any, conds: list[Any], params: sc.PageParams, *opts: Any
) -> tuple[list[Any], int]:
    total = (await db.execute(select(func.count()).select_from(model).where(*conds))).scalar_one()
    q = select(model).options(*opts).where(*conds).order_by(model.created_at.desc())
    res = await db.execute(q.offset(params.offset).limit(params.page_size))
    return list(res.scalars().unique().all()), total


@router.get("/users", response_model=sc.PagedResponse[sc.AdminUserOut], dependencies=[_MANAGE])
async def list_users(
    db: DbDep,
    status: str | None = None,
    q: str | None = Query(default=None, max_length=128),
    params: sc.PageParams = Depends(),
) -> sc.PagedResponse[sc.AdminUserOut]:
    conds: list[Any] = [AuthUser.status == status] if status else []
    if q:
        like = f"%{q.lower()}%"
        conds.append(
            func.lower(AuthUser.username).like(like) | func.lower(AuthUser.email).like(like)
        )
    users, total = await _paginate(
        db,
        AuthUser,
        conds,
        params,
        selectinload(AuthUser.credentials),
        selectinload(AuthUser.user_roles),
    )
    by_role = await _perms_by_role(db, {ur.role_id for u in users for ur in u.user_roles})
    return sc.PagedResponse.build([_to_admin_out(u, by_role) for u in users], total, params)


@router.get("/users/{user_id}", response_model=sc.AdminUserOut, dependencies=[_MANAGE])
async def get_user(user_id: uuid.UUID, db: DbDep) -> sc.AdminUserOut:
    return await _detail(db, user_id)


@router.post(
    "/users", response_model=sc.ProvisionUserResponse, status_code=201, dependencies=[_MANAGE, CSRF]
)
async def provision_user(
    req: sc.ProvisionUserRequest, request: Request, db: DbDep, acting: SessionUserDep
) -> sc.ProvisionUserResponse:
    user, pw, exp = await svc.provision_user(
        db,
        username=req.username,
        email=str(req.email),
        display_name=req.display_name,
        roles=req.roles,
        acting_user=acting,
        request=request,
    )
    return sc.ProvisionUserResponse(
        user=await _detail(db, user.id), initial_password=pw, expires_at=exp
    )


@router.post(
    "/users/{user_id}/suspend", response_model=sc.AdminUserOut, dependencies=[_MANAGE, CSRF]
)
async def suspend_user(
    user_id: uuid.UUID,
    req: sc.SuspendRequest,
    request: Request,
    db: DbDep,
    redis: RedisDep,
    acting: SessionUserDep,
) -> sc.AdminUserOut:
    target = await svc.load_user(db, user_id)
    _not_self(acting, target)
    if target.status != "active":
        raise http_error(
            409, "INVALID_STATE_TRANSITION", f"仅 active 用户可停用（当前 {target.status}）"
        )
    before, target.status, target.status_reason = target.status, "suspended", req.reason
    await db.commit()
    await SessionService(redis).revoke_all_user_sessions(db, target.id)
    info = {"target_user_id": str(target.id), "before": before, "reason": req.reason}
    await _audit(db, "auth.user.suspended", "SUCCESS", acting.id, request, info)
    return await _detail(db, user_id)


@router.post(
    "/users/{user_id}/reactivate", response_model=sc.AdminUserOut, dependencies=[_MANAGE, CSRF]
)
async def reactivate_user(
    user_id: uuid.UUID, request: Request, db: DbDep, acting: SessionUserDep
) -> sc.AdminUserOut:
    target = await svc.load_user(db, user_id)
    if target.status != "suspended":
        raise http_error(
            409, "INVALID_STATE_TRANSITION", f"仅 suspended 用户可重新启用（当前 {target.status}）"
        )
    target.status, target.status_reason = "active", None
    target.failed_attempts, target.locked_until = 0, None
    await db.commit()
    await _audit(
        db,
        "auth.user.reactivated",
        "SUCCESS",
        acting.id,
        request,
        {"target_user_id": str(target.id)},
    )
    return await _detail(db, user_id)


@router.put("/users/{user_id}/roles", response_model=sc.AdminUserOut, dependencies=[_ROLES, CSRF])
async def replace_roles(
    user_id: uuid.UUID,
    req: sc.ReplaceRolesRequest,
    request: Request,
    db: DbDep,
    redis: RedisDep,
    acting: SessionUserDep,
) -> sc.AdminUserOut:
    target = await svc.load_user(db, user_id)
    _not_self(acting, target)
    await svc.ensure_roles_exist(db, req.roles)
    existing = list(target.user_roles)
    current, wanted = {u.role_id for u in existing}, set(req.roles)
    for ur in existing:
        if ur.role_id not in wanted:
            await db.delete(ur)
    db.add_all(
        [
            AuthUserRole(user_id=target.id, role_id=r, assigned_by=acting.id)
            for r in wanted - current
        ]
    )
    await db.commit()
    await SessionService(redis).revoke_all_user_sessions(db, target.id)
    info = {"target_user_id": str(target.id), "before": sorted(current), "after": sorted(req.roles)}
    await _audit(db, "auth.user.roles.changed", "SUCCESS", acting.id, request, info)
    return await _detail(db, user_id)


@router.post(
    "/users/{user_id}/reset-password",
    response_model=sc.ResetPasswordResponse,
    dependencies=[_MANAGE, CSRF],
)
async def reset_password(
    user_id: uuid.UUID, request: Request, db: DbDep, redis: RedisDep, acting: SessionUserDep
) -> sc.ResetPasswordResponse:
    target = await svc.load_user(db, user_id)
    pw, exp = svc.issue_temp_password()
    cred = password_credential(target)
    if cred is None:
        cred = AuthCredential(user_id=target.id)
        db.add(cred)
    cred.password_hash, cred.password_updated_at = hash_password(pw), datetime.now(UTC)
    cred.must_change_password, cred.temp_password_expires_at = True, exp
    await db.commit()
    await SessionService(redis).revoke_all_user_sessions(db, target.id)
    info = {"target_user_id": str(target.id), "temp_password_expires_at": exp.isoformat()}
    await _audit(db, "auth.user.password.reset", "SUCCESS", acting.id, request, info)
    return sc.ResetPasswordResponse(
        user=await _detail(db, target.id), initial_password=pw, expires_at=exp
    )


@router.get("/roles", response_model=list[sc.RoleOut], dependencies=[_MANAGE])
async def list_roles(db: DbDep) -> list[sc.RoleOut]:
    roles = (await db.execute(select(AuthRole).order_by(AuthRole.id))).scalars().all()
    by_role = await _perms_by_role(db, {r.id for r in roles})
    return [
        sc.RoleOut.model_validate(r).model_copy(
            update={"permissions": sorted(by_role.get(r.id, []))}
        )
        for r in roles
    ]


@router.get("/audit", response_model=sc.PagedResponse[sc.AuditEventOut], dependencies=[_AUDIT])
async def list_audit(
    db: DbDep,
    user_id: uuid.UUID | None = None,
    event_type: str | None = None,
    params: sc.PageParams = Depends(),
) -> sc.PagedResponse[sc.AuditEventOut]:
    conds: list[Any] = []
    if user_id:
        conds.append(AuthAuditEvent.user_id == user_id)
    if event_type:
        conds.append(AuthAuditEvent.event_type == event_type)
    rows, total = await _paginate(db, AuthAuditEvent, conds, params)
    return sc.PagedResponse.build([sc.AuditEventOut.model_validate(r) for r in rows], total, params)
