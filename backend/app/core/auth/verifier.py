"""Principal Assertion token verifier and zero-trust header sanitizer."""

import logging
from typing import Any

import jwt
from fastapi import HTTPException, Request
from jwt.types import Options

from app.config import settings
from app.core.auth.jwks import JwksClient, jwks_client
from app.core.auth.principal import Principal

logger = logging.getLogger(__name__)
ASSERTION_HEADER, AUTHORIZATION_HEADER, BEARER_PREFIX = (
    "X-Principal-Assertion",
    "Authorization",
    "Bearer ",
)
_JWT_OPTS: Options = {
    "verify_signature": True,
    "verify_exp": True,
    "verify_nbf": True,
    "verify_iss": True,
    "verify_aud": True,
    "require": ["exp", "iss", "aud", "sub"],
}


def _split_claim(raw: Any) -> list[str]:
    if not raw:
        return []
    return [x.strip() for x in raw.split(",") if x.strip()] if isinstance(raw, str) else list(raw)


class AssertionVerifier:
    """Verifies RS256 signed Principal Assertion tokens against JWKS keys."""

    def __init__(
        self,
        client: JwksClient | None = None,
        issuer: str | None = None,
        audience: str | None = None,
        leeway: int | None = None,
    ) -> None:
        self.jwks = client or jwks_client
        self._issuer, self._audience, self._leeway = issuer, audience, leeway

    @property
    def issuer(self) -> str:
        return settings.auth_issuer if self._issuer is None else self._issuer

    @property
    def audience(self) -> str:
        return settings.auth_audience if self._audience is None else self._audience

    @property
    def leeway(self) -> int:
        return settings.auth_leeway if self._leeway is None else self._leeway

    def extract_token(self, request: Request) -> str | None:
        if raw := request.headers.get(ASSERTION_HEADER):
            return raw.strip()
        auth = request.headers.get(AUTHORIZATION_HEADER)
        return auth[7:].strip() if auth and auth.startswith(BEARER_PREFIX) else None

    async def verify_token(self, token: str, trace_id: str | None = None) -> Principal:
        try:
            key = await self.jwks.get_key_for_token(token)
        except Exception as exc:
            logger.warning("JWKS key resolution failed: %s", exc)
            raise HTTPException(
                401, f"Invalid assertion token: key resolution error ({exc})"
            ) from exc
        try:
            iss = list({self.issuer, "stock-auth-service", "stock-bot-auth"})
            aud = list({self.audience, "stock-api", "urn:stock-bot:api"})
            payload: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=iss,
                audience=aud,
                leeway=self.leeway,
                options=_JWT_OPTS,
            )
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(401, "Assertion token expired") from exc
        except jwt.InvalidTokenError as exc:
            raise HTTPException(401, f"Invalid assertion token: {exc}") from exc
        if not (sub := str(payload.get("sub", ""))):
            raise HTTPException(401, "Invalid assertion token: missing 'sub' claim")
        return Principal(
            user_id=sub,
            username=payload.get("username", sub),
            email=payload.get("email"),
            roles=_split_claim(payload.get("roles")),
            permissions=_split_claim(payload.get("permissions")),
            trace_id=trace_id or payload.get("jti") or payload.get("trace_id"),
            session_id=payload.get("session_id"),
            is_authenticated=True,
        )

    async def authenticate_request(self, request: Request, required: bool = True) -> Principal:
        trace_id = request.headers.get("X-Request-Id") or request.headers.get("X-Trace-Id")
        if not settings.auth_enabled:
            return Principal(
                user_id="anonymous-admin",
                username="admin",
                roles=["admin"],
                permissions=["*:*"],
                trace_id=trace_id,
                is_authenticated=True,
            )
        if not (token := self.extract_token(request)):
            if required:
                raise HTTPException(401, "Authentication credentials required")
            return Principal.anonymous(trace_id=trace_id)
        try:
            return await self.verify_token(token, trace_id=trace_id)
        except HTTPException:
            if not required:
                logger.warning("Optional auth token rejected; falling back to anonymous")
                return Principal.anonymous(trace_id=trace_id)
            raise


verifier = AssertionVerifier()
