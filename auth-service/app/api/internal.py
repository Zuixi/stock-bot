"""Health, JWKS, and internal Gateway API routes."""

import hmac
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import schemas as sc
from app.api.deps import DbDep, RedisDep
from app.config import settings
from app.core import http_error
from app.core.jwt_signer import key_manager
from app.services.session_service import SessionService

system_router = APIRouter(tags=["System"])


@system_router.get("/health/live")
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@system_router.get("/health/ready")
async def readiness(db: DbDep, redis: RedisDep) -> JSONResponse:
    async def _ok(coro: Any) -> bool:
        try:
            return bool(await coro)
        except Exception:
            return False

    db_ok, redis_ok = await _ok(db.execute(text("SELECT 1"))), await _ok(redis.ping())
    ready = db_ok and redis_ok
    body = {"status": "ready" if ready else "not_ready", "database": db_ok, "redis": redis_ok}
    return JSONResponse(status_code=200 if ready else 503, content=body)


@system_router.get("/.well-known/jwks.json")
@system_router.get("/auth/jwks.json")
@system_router.get("/jwks.json")
async def get_jwks() -> dict[str, list[dict[str, Any]]]:
    return key_manager.get_jwks()


async def require_internal_token(request: Request) -> None:
    if expected := settings.internal_api_token:
        supplied = request.headers.get("X-Internal-Token")
        if not supplied or not hmac.compare_digest(expected, supplied):
            raise http_error(401, "AUTH_UNAUTHORIZED", "内部服务令牌缺失或无效")


router = APIRouter(
    prefix="/internal", tags=["Internal"], dependencies=[Depends(require_internal_token)]
)


@router.post("/session/introspect", response_model=sc.SessionIntrospectResponse)
async def introspect_session(
    req: sc.SessionIntrospectRequest, redis: RedisDep
) -> sc.SessionIntrospectResponse:
    res = await SessionService(redis).introspect_session(req.session_id, req.csrf_token)
    return sc.SessionIntrospectResponse(**res)


@router.post("/principal/assertion", response_model=sc.PrincipalAssertionResponse)
async def create_principal_assertion(
    req: sc.PrincipalAssertionRequest, redis: RedisDep
) -> sc.PrincipalAssertionResponse:
    data = await SessionService(redis).get_session(req.session_id, extend_ttl=True)
    if not data:
        raise http_error(401, "AUTH_UNAUTHORIZED", "会话不存在或已过期")
    if str(data.get("must_change_password", "")).strip().lower() == "true":
        raise http_error(403, "AUTH_PASSWORD_CHANGE_REQUIRED", "首次登录需修改临时密码")
    ttl = req.ttl or 60
    token = key_manager.sign_assertion(
        data["user_id"],
        data["username"],
        data["roles"],
        data["permissions"],
        data["session_id"],
        ttl,
        req.custom_claims,
    )
    return sc.PrincipalAssertionResponse(
        assertion_token=token, expires_in=ttl, kid=key_manager.kid, algorithm=key_manager.algorithm
    )
