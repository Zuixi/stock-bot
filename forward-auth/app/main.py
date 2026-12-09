"""Traefik forward-auth sidecar: session cookie -> Principal Assertion + CSRF."""

import asyncio
import base64
import json
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse

from app.config import settings

CSRF_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
REQ_ID = "X-Request-Id"


class UpstreamAuthError(Exception):
    pass


class PasswordChangeRequiredError(Exception):
    def __init__(self, code: str = "AUTH_PASSWORD_CHANGE_REQUIRED") -> None:
        super().__init__(code)
        self.code = code


def _extract_jwt_bounds(token: str) -> tuple[float | None, float | None]:
    """Read unverified wall-clock iat/exp from a JWT so cache detects clock jumps."""
    parts = token.split(".")
    if len(parts) != 3:
        return None, None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded))
        if not isinstance(claims, dict):
            return None, None
        raw_iat, raw_exp = claims.get("iat"), claims.get("exp")
        iat = float(raw_iat) if isinstance(raw_iat, (int, float)) else None
        exp = float(raw_exp) if isinstance(raw_exp, (int, float)) else None
        return iat, exp
    except Exception:
        return None, None


class AssertionCache:
    """In-memory TTL cache with single-flight locking and wall-clock jump protection."""

    def __init__(
        self,
        ttl_seconds: int,
        *,
        exp_margin_seconds: float = 5.0,
        iat_margin_seconds: float = 2.0,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.exp_margin_seconds = exp_margin_seconds
        self.iat_margin_seconds = iat_margin_seconds
        self._entries: dict[str, tuple[str, float, float | None, float | None]] = {}
        self._lock = asyncio.Lock()

    def _is_valid(self, entry: tuple[str, float, float | None, float | None]) -> bool:
        _, mono_exp, jwt_iat, jwt_exp = entry
        if mono_exp <= time.monotonic():
            return False
        now_wall = time.time()
        if jwt_exp is not None and now_wall >= jwt_exp - self.exp_margin_seconds:
            return False
        if jwt_iat is not None and now_wall < jwt_iat - self.iat_margin_seconds:
            return False
        return True

    async def get_or_fetch(self, session_id: str, fetch: Callable[[], Awaitable[str]]) -> str:
        async with self._lock:
            entry = self._entries.get(session_id)
            if entry is not None and self._is_valid(entry):
                return entry[0]
            token = await fetch()
            jwt_iat, jwt_exp = _extract_jwt_bounds(token)
            self._entries[session_id] = (
                token,
                time.monotonic() + self.ttl_seconds,
                jwt_iat,
                jwt_exp,
            )
            return token


def parse_session_cookie(cookie_header: str | None, cookie_name: str) -> str | None:
    for part in (cookie_header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == cookie_name:
            return value or None
    return None


async def _post_auth(client: httpx.AsyncClient, path: str, body: dict[str, Any]) -> httpx.Response:
    hdrs = {"X-Internal-Token": settings.internal_api_token} if settings.internal_api_token else {}
    return await client.post(f"{settings.auth_service_url}{path}", json=body, headers=hdrs)


async def _fetch_assertion(client: httpx.AsyncClient, sid: str) -> str:
    resp = await _post_auth(client, "/internal/principal/assertion", {"session_id": sid})
    if resp.status_code == 403:
        try:
            code = resp.json().get("code", "AUTH_PASSWORD_CHANGE_REQUIRED")
        except ValueError:
            code = "AUTH_PASSWORD_CHANGE_REQUIRED"
        raise PasswordChangeRequiredError(code)
    if resp.status_code != 200 or not (token := resp.json().get("assertion_token")):
        raise UpstreamAuthError(f"assertion failed: {resp.status_code}")
    return str(token)


async def _check_csrf(client: httpx.AsyncClient, sid: str, token: str | None) -> bool:
    resp = await _post_auth(
        client, "/internal/session/introspect", {"session_id": sid, "csrf_token": token}
    )
    if resp.status_code != 200:
        raise UpstreamAuthError(f"introspect returned {resp.status_code}")
    return resp.json().get("csrf_valid") is True


def _err(status_code: int, code: str, message: str, tid: str) -> JSONResponse:
    content = {"code": code, "message": message, "details": None, "trace_id": tid}
    return JSONResponse(status_code=status_code, content=content, headers={REQ_ID: tid})


def create_app(http_client: httpx.AsyncClient | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        if getattr(app.state, "http", None) is None:
            app.state.http = http_client or httpx.AsyncClient(timeout=settings.http_timeout_seconds)
        yield
        if app.state.owns_http_client and getattr(app.state, "http", None) is not None:
            await app.state.http.aclose()
            app.state.http = None

    app = FastAPI(
        title="stock-bot-forward-auth",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.owns_http_client = http_client is None
    app.state.assertion_cache = AssertionCache(settings.assertion_cache_ttl)
    if http_client is not None:
        app.state.http = http_client

    @app.get("/healthz")
    async def healthz() -> PlainTextResponse:
        return PlainTextResponse("ok")

    @app.api_route("/verify", methods=["GET", "POST"])
    async def verify(request: Request) -> Response:
        tid = request.headers.get(REQ_ID) or f"req-{uuid.uuid4()}"
        sid = parse_session_cookie(request.headers.get("cookie"), settings.session_cookie_name)
        if not sid:
            return Response(status_code=200)

        client, cache = request.app.state.http, request.app.state.assertion_cache
        try:
            assertion = await cache.get_or_fetch(sid, lambda: _fetch_assertion(client, sid))
            method = (request.headers.get("X-Forwarded-Method") or request.method).upper()
            if method in CSRF_METHODS and not await _check_csrf(
                client, sid, request.headers.get("X-CSRF-Token")
            ):
                return _err(403, "AUTH_CSRF_FAILED", "CSRF 校验失败", tid)
        except PasswordChangeRequiredError as exc:
            return _err(403, exc.code, "首次登录需修改临时密码后才能访问", tid)
        except (httpx.TransportError, UpstreamAuthError):
            return _err(503, "UPSTREAM_UNAVAILABLE", "认证服务暂不可用，请稍后重试", tid)
        return Response(status_code=200, headers={"X-Principal-Assertion": assertion, REQ_ID: tid})

    return app


app = create_app()
