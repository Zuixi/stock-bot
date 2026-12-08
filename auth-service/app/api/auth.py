"""Authentication and session management API routes."""

import hmac
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app import schemas as sc
from app.api.deps import (
    CsrfHeader,
    DbDep,
    RedisDep,
    SessionCookie,
    SessionUserDep,
    verify_session_csrf,
)
from app.config import settings
from app.core import crypto, http_error
from app.core.user_status import login_denial, password_credential
from app.models import AuthUser
from app.services import auth_service as svc
from app.services.auth_service import extract_client_meta as _extract_client_meta
from app.services.session_service import SessionService

router = APIRouter(prefix="/auth", tags=["Auth"])
_audit = svc.record_audit_event
_DENIAL_EVENTS = {
    "AUTH_ACCOUNT_SUSPENDED": "auth.login.suspended",
    "AUTH_TEMP_PASSWORD_EXPIRED": "auth.login.temp_password_expired",
    "AUTH_INVALID_CREDENTIALS": "auth.login.locked",
}


async def _csrf_double_submit(
    cookie: Annotated[str | None, Cookie(alias="stockbot_csrf")] = None, csrf: CsrfHeader = None
) -> None:
    if not cookie or not csrf or not hmac.compare_digest(cookie, csrf):
        raise http_error(403, "AUTH_CSRF_FAILED", "CSRF 校验失败")


def _set_cookie(resp: Response, key: str, value: str, max_age: int, *, httponly: bool) -> None:
    resp.set_cookie(
        key=key,
        value=value,
        max_age=max_age,
        expires=max_age,
        path="/",
        domain=settings.cookie_domain,
        secure=settings.cookie_secure,
        httponly=httponly,
        samesite=settings.cookie_samesite,
    )


@router.post("/register", dependencies=[Depends(_csrf_double_submit)])
async def register() -> None:
    raise http_error(403, "AUTH_REGISTRATION_DISABLED", "本系统为邀请制，请联系管理员开户")


@router.post("/login", response_model=sc.AuthResponse, dependencies=[Depends(_csrf_double_submit)])
async def login(
    req: sc.UserLoginRequest, request: Request, response: Response, db: DbDep, redis: RedisDep
) -> sc.AuthResponse:
    now, ident = datetime.now(UTC), func.lower(req.username_or_email)
    stmt = (
        select(AuthUser)
        .options(selectinload(AuthUser.credentials))
        .where(or_(func.lower(AuthUser.username) == ident, func.lower(AuthUser.email) == ident))
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    cred = password_credential(user) if user else None

    if user is None or cred is None or not cred.password_hash:
        crypto.verify_and_update_password(req.password, svc.dummy_hash())
        info = {"target": req.username_or_email, "reason": "user_not_found"}
        await _audit(db, "auth.login.failed", "FAILED", None, request, info)
        raise http_error(401, "AUTH_INVALID_CREDENTIALS", "用户名或密码错误")

    ok, rehash = crypto.verify_and_update_password(req.password, cred.password_hash)
    if not ok:
        user.failed_attempts += 1
        if user.failed_attempts >= 5:
            user.status, user.locked_until = "locked", now + timedelta(minutes=15)
        await db.commit()
        info_fail = {"failed_attempts": user.failed_attempts}
        await _audit(db, "auth.login.failed", "FAILED", user.id, request, info_fail)
        raise http_error(401, "AUTH_INVALID_CREDENTIALS", "用户名或密码错误")

    if denial := login_denial(user, now):
        st, code, msg = denial
        ev = _DENIAL_EVENTS.get(code, "auth.login.denied")
        await _audit(db, ev, "DENIED", user.id, request, {"denial_code": code})
        raise http_error(st, code, msg)

    if user.status == "locked":
        user.status = "active"
    if rehash:
        cred.password_hash, cred.password_updated_at = rehash, now
    user.failed_attempts, user.locked_until, user.last_login_at = 0, None, now
    await db.commit()

    roles, perms = await svc.get_user_roles_and_permissions(db, user.id)
    ip, ua = _extract_client_meta(request)
    must_chg = bool(cred.must_change_password)
    sid, csrf, ttl = await SessionService(redis).create_session(
        db, user.id, user.username, roles, perms, ip, ua, must_change_password=must_chg
    )
    await _audit(
        db,
        "auth.login.success",
        "SUCCESS",
        user.id,
        request,
        {"session_id_hash": crypto.hash_token(sid)},
    )
    _set_cookie(response, settings.session_cookie_name, sid, ttl, httponly=True)
    _set_cookie(response, settings.csrf_cookie_name, csrf, ttl, httponly=False)
    return sc.AuthResponse(user=svc.build_user_out(user, roles, perms), expires_in=ttl)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: DbDep,
    redis: RedisDep,
    sid: SessionCookie = None,
    csrf: CsrfHeader = None,
) -> dict[str, str]:
    if sid and (data := await SessionService(redis).get_session(sid, extend_ttl=False)):
        if not crypto.verify_csrf_token(data.get("csrf_token", ""), csrf or ""):
            raise http_error(403, "AUTH_CSRF_FAILED", "CSRF 校验失败")
        uid = uuid.UUID(data["user_id"]) if data.get("user_id") else None
        await SessionService(redis).revoke_session(db, sid)
        await _audit(
            db, "auth.logout", "SUCCESS", uid, request, {"session_id_hash": crypto.hash_token(sid)}
        )
    for key in (settings.session_cookie_name, settings.csrf_cookie_name):
        response.delete_cookie(key=key, path="/", domain=settings.cookie_domain)
    return {"message": "已成功退出登录"}


@router.get("/session", response_model=sc.UserOut)
@router.get("/me", response_model=sc.UserOut)
async def get_current_session_user(user: SessionUserDep, db: DbDep) -> sc.UserOut:
    roles, perms = await svc.get_user_roles_and_permissions(db, user.id)
    return svc.build_user_out(user, roles, perms)


@router.get("/csrf", response_model=sc.CsrfResponse)
async def get_csrf_token(
    response: Response, redis: RedisDep, sid: SessionCookie = None
) -> sc.CsrfResponse:
    data = await SessionService(redis).get_session(sid, extend_ttl=True) if sid else None
    csrf = (data or {}).get("csrf_token") or crypto.generate_csrf_token()
    _set_cookie(response, settings.csrf_cookie_name, csrf, settings.session_ttl, httponly=False)
    return sc.CsrfResponse(csrf_token=csrf)


@router.get("/sessions", response_model=list[sc.SessionOut])
async def list_active_sessions(
    user: SessionUserDep, db: DbDep, redis: RedisDep, sid: SessionCookie = None
) -> list[sc.SessionOut]:
    return await SessionService(redis).list_user_sessions(db, user.id, sid)


@router.delete("/sessions/{target_session_id}")
async def revoke_session_by_id(
    target_session_id: str, user: SessionUserDep, db: DbDep, redis: RedisDep
) -> dict[str, str]:
    ssvc = SessionService(redis)
    target = await ssvc.get_session(target_session_id, extend_ttl=False)
    if target and target.get("user_id") != str(user.id):
        raise http_error(403, "AUTH_FORBIDDEN", "无权操作其他用户的会话")
    await ssvc.revoke_session(db, target_session_id)
    return {"message": "会话已成功撤销"}


@router.patch("/profile", response_model=sc.UserOut)
async def update_profile(
    req: sc.UpdateProfileRequest,
    request: Request,
    user: SessionUserDep,
    db: DbDep,
    redis: RedisDep,
    sid: SessionCookie = None,
    csrf: CsrfHeader = None,
) -> sc.UserOut:
    await verify_session_csrf(request, redis, sid=sid, csrf=csrf)
    before = {"username": user.username, "email": user.email, "display_name": user.display_name}
    new_u = req.username if req.username is not None else user.username
    new_e = str(req.email) if req.email is not None else user.email
    if new_u != user.username or new_e != user.email:
        await svc.ensure_unique_identity(db, new_u, new_e, exclude_user_id=user.id)
    user.username, user.email = new_u, new_e
    if req.display_name is not None:
        user.display_name = req.display_name or None
    await db.commit()

    after = {"username": user.username, "email": user.email, "display_name": user.display_name}
    await _audit(
        db,
        "auth.user.profile.updated",
        "SUCCESS",
        user.id,
        request,
        {"before": before, "after": after},
    )
    if sid and user.username != before["username"]:
        await SessionService(redis).set_field(sid, "username", user.username)
    roles, perms = await svc.get_user_roles_and_permissions(db, user.id)
    return svc.build_user_out(user, roles, perms)


@router.post("/change-password", dependencies=[Depends(verify_session_csrf)])
async def change_password(
    req: sc.ChangePasswordRequest,
    request: Request,
    user: SessionUserDep,
    db: DbDep,
    redis: RedisDep,
    sid: SessionCookie = None,
) -> dict[str, str]:
    cred = password_credential(user)
    if not cred or not cred.password_hash:
        raise http_error(401, "AUTH_INVALID_CREDENTIALS", "未设置密码认证凭证")
    if not crypto.verify_password(req.current_password, cred.password_hash):
        await _audit(db, "auth.user.password.change_failed", "FAILED", user.id, request)
        raise http_error(401, "AUTH_INVALID_CREDENTIALS", "当前密码不正确")

    cred.password_hash = crypto.hash_password(req.new_password)
    cred.password_updated_at = datetime.now(UTC)
    cred.must_change_password, cred.temp_password_expires_at = False, None
    user.failed_attempts, user.locked_until = 0, None
    await db.commit()

    ssvc = SessionService(redis)
    await ssvc.revoke_all_user_sessions(db, user.id, keep_session_id=sid)
    if sid:
        await ssvc.set_field(sid, "must_change_password", "False")
    await _audit(
        db, "auth.user.password.changed", "SUCCESS", user.id, request, {"self_service": True}
    )
    return {"message": "密码已修改，其他设备已退出登录"}
