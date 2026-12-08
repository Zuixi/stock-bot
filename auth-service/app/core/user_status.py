"""Login denial matrix as pure functions (ADR 0010)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models import AuthCredential, AuthUser

LOGINABLE = frozenset({"active"})
LEGACY_UNUSED = frozenset({"pending_verification"})

DENIAL_LOCKED = (401, "AUTH_INVALID_CREDENTIALS", "账户已因连续错误被临时锁定，请稍后重试")
DENIAL_SUSPENDED = (403, "AUTH_ACCOUNT_SUSPENDED", "账号已被停用")
DENIAL_TEMP_PASSWORD_EXPIRED = (
    403,
    "AUTH_TEMP_PASSWORD_EXPIRED",
    "临时密码已过期，请联系管理员重新签发",
)
DENIAL_STATUS = (403, "AUTH_FORBIDDEN", "账户状态异常，无法登录")


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def password_credential(user: AuthUser) -> AuthCredential | None:
    return next((c for c in user.credentials if c.auth_type == "password"), None)


def temp_password_expired(credential: AuthCredential | None, now: datetime) -> bool:
    if credential is None or not credential.must_change_password:
        return False
    exp = credential.temp_password_expires_at
    return exp is not None and _utc(exp) <= _utc(now)


def login_denial(user: AuthUser, now: datetime | None = None) -> tuple[int, str, str] | None:
    now_utc = _utc(now or datetime.now(UTC))
    if user.status == "locked":
        lu = user.locked_until
        return DENIAL_LOCKED if lu is not None and _utc(lu) > now_utc else None
    if user.status == "suspended":
        st, code, msg = DENIAL_SUSPENDED
        return (st, code, f"{msg}：{user.status_reason}" if user.status_reason else msg)
    if user.status not in LOGINABLE:
        return DENIAL_STATUS
    if temp_password_expired(password_credential(user), now_utc):
        return DENIAL_TEMP_PASSWORD_EXPIRED
    return None
