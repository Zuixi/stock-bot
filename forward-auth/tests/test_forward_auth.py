"""Offline tests for the forward-auth sidecar /verify flow (auth-service mocked)."""

import json
from collections.abc import AsyncGenerator, Callable
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.main import create_app

AUTH_BASE = "http://auth.test"
VALID_SESSION = "sess_valid"
INVALID_SESSION = "sess_expired"
GOOD_CSRF = "good-csrf"


def _default_handler(request: httpx.Request) -> httpx.Response:
    """Mock auth-service internal API."""
    if request.url.path == "/internal/principal/assertion":
        body = _json_body(request)
        if body.get("session_id") == VALID_SESSION:
            return httpx.Response(
                200,
                json={"assertion_token": f"assertion-for-{VALID_SESSION}", "expires_in": 60},
            )
        return httpx.Response(401, json={"code": "AUTH_UNAUTHORIZED"})
    if request.url.path == "/internal/session/introspect":
        body = _json_body(request)
        return httpx.Response(
            200,
            json={"active": True, "csrf_valid": body.get("csrf_token") == GOOD_CSRF},
        )
    return httpx.Response(404, json={})


def _json_body(request: httpx.Request) -> dict[str, Any]:
    return json.loads(request.content.decode("utf-8"))


def _build_app(
    monkeypatch: pytest.MonkeyPatch,
    calls: list[httpx.Request],
    handler: Callable[[httpx.Request], httpx.Response] = _default_handler,
) -> FastAPI:
    """Build a forward-auth app whose auth-service calls go through MockTransport."""

    def recording_handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    monkeypatch.setattr(settings, "auth_service_url", AUTH_BASE)
    monkeypatch.setattr(settings, "internal_api_token", "internal-secret")
    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(recording_handler), base_url=AUTH_BASE
    )
    return create_app(http_client=http_client)


def assertion_calls(calls: list[httpx.Request]) -> list[httpx.Request]:
    return [c for c in calls if c.url.path == "/internal/principal/assertion"]


@pytest.fixture
def calls() -> list[httpx.Request]:
    return []


@pytest.fixture
def app_with_mock(calls: list[httpx.Request], monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    return _build_app(monkeypatch, calls)


@pytest.fixture
async def gateway_client(app_with_mock: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app_with_mock)
    async with AsyncClient(transport=transport, base_url="http://gateway") as ac:
        yield ac


# ── Tests ────────────────────────────────────────────────────────────────────


async def test_no_cookie_anonymous_passthrough(
    gateway_client: AsyncClient, calls: list[httpx.Request]
) -> None:
    """Requests without a session cookie pass through untouched (no auth calls)."""
    resp = await gateway_client.get("/verify")
    assert resp.status_code == 200
    assert "x-principal-assertion" not in resp.headers
    assert calls == []


async def test_session_gets_assertion_injected(
    gateway_client: AsyncClient, calls: list[httpx.Request]
) -> None:
    """Valid session cookie -> 200 with X-Principal-Assertion header set.

    Traefik issues the forward-auth subrequest as GET; read requests never touch
    the introspect (CSRF) endpoint.
    """
    resp = await gateway_client.get(
        "/verify", headers={"Cookie": f"stockbot_session={VALID_SESSION}"}
    )
    assert resp.status_code == 200
    assert resp.headers["x-principal-assertion"] == f"assertion-for-{VALID_SESSION}"
    assert len(assertion_calls(calls)) == 1, "auth-service must have been contacted once"
    assert assertion_calls(calls)[0].headers["x-internal-token"] == "internal-secret"
    assert all(c.url.path != "/internal/session/introspect" for c in calls)


async def test_csrf_failure_returns_403(gateway_client: AsyncClient) -> None:
    """Original POST with wrong CSRF token -> 403 AUTH_CSRF_FAILED, trace_id forwarded."""
    resp = await gateway_client.get(
        "/verify",
        headers={
            "Cookie": f"stockbot_session={VALID_SESSION}",
            "X-Forwarded-Method": "POST",
            "X-CSRF-Token": "wrong-csrf",
            "X-Request-Id": "req-fixed-123",
        },
    )
    assert resp.status_code == 403
    body = resp.json()
    assert body["code"] == "AUTH_CSRF_FAILED"
    assert body["message"] == "CSRF 校验失败"
    assert body["details"] is None
    assert body["trace_id"] == "req-fixed-123"
    assert resp.headers["x-request-id"] == "req-fixed-123"


async def test_csrf_valid_write_passes(gateway_client: AsyncClient) -> None:
    """Original POST with valid CSRF token -> 200 with assertion header."""
    resp = await gateway_client.get(
        "/verify",
        headers={
            "Cookie": f"stockbot_session={VALID_SESSION}",
            "X-Forwarded-Method": "POST",
            "X-CSRF-Token": GOOD_CSRF,
        },
    )
    assert resp.status_code == 200
    assert "x-principal-assertion" in resp.headers


async def test_get_requests_skip_csrf(
    gateway_client: AsyncClient, calls: list[httpx.Request]
) -> None:
    """Original GET never calls the introspect endpoint."""
    resp = await gateway_client.get(
        "/verify",
        headers={
            "Cookie": f"stockbot_session={VALID_SESSION}",
            "X-Forwarded-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert "x-principal-assertion" in resp.headers
    assert all(c.url.path != "/internal/session/introspect" for c in calls)


async def test_post_subrequest_also_accepted(gateway_client: AsyncClient) -> None:
    """/verify must answer POST too (in case Traefik preserves the original method
    in future versions); without X-Forwarded-Method the actual method decides."""
    resp = await gateway_client.post(
        "/verify", headers={"Cookie": f"stockbot_session={VALID_SESSION}"}
    )
    assert resp.status_code == 403  # write method without CSRF token


async def test_auth_service_down_fails_closed_503(monkeypatch: pytest.MonkeyPatch) -> None:
    """auth-service connection error -> fail closed 503 for session-bearing request."""

    def down_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    calls: list[httpx.Request] = []
    app = _build_app(monkeypatch, calls, handler=down_handler)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://gateway") as ac:
        resp = await ac.get(
            "/verify",
            headers={"Cookie": f"stockbot_session={VALID_SESSION}", "X-Request-Id": "req-x"},
        )
    assert resp.status_code == 503
    body = resp.json()
    assert body["code"] == "UPSTREAM_UNAVAILABLE"
    assert body["trace_id"] == "req-x"

    # Anonymous requests still pass through even when auth-service is down.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://gateway") as ac:
        anon = await ac.get("/verify")
    assert anon.status_code == 200


async def test_invalid_session_fails_closed_503(
    monkeypatch: pytest.MonkeyPatch, calls: list[httpx.Request]
) -> None:
    """auth-service non-200 (e.g. expired session) -> fail closed 503."""
    app = _build_app(monkeypatch, calls)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://gateway") as ac:
        resp = await ac.get("/verify", headers={"Cookie": f"stockbot_session={INVALID_SESSION}"})
    assert resp.status_code == 503
    assert resp.json()["code"] == "UPSTREAM_UNAVAILABLE"


async def test_assertion_cache_hit_skips_second_fetch(
    monkeypatch: pytest.MonkeyPatch, calls: list[httpx.Request]
) -> None:
    """Second request for the same session must be served from cache (no 2nd call)."""
    app = _build_app(monkeypatch, calls)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://gateway") as ac:
        first = await ac.get("/verify", headers={"Cookie": f"stockbot_session={VALID_SESSION}"})
        second = await ac.get("/verify", headers={"Cookie": f"stockbot_session={VALID_SESSION}"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.headers["x-principal-assertion"] == second.headers["x-principal-assertion"]
    assert len(assertion_calls(calls)) == 1, "cache hit must not re-fetch assertion"


async def test_different_sessions_not_shared(
    monkeypatch: pytest.MonkeyPatch, calls: list[httpx.Request]
) -> None:
    """Cache keys are per-session: another session triggers its own fetch."""
    app = _build_app(monkeypatch, calls)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://gateway") as ac:
        await ac.get("/verify", headers={"Cookie": f"stockbot_session={VALID_SESSION}"})
        await ac.get("/verify", headers={"Cookie": "stockbot_session=sess_other"})

    assert len(assertion_calls(calls)) == 2


async def test_healthz(monkeypatch: pytest.MonkeyPatch, calls: list[httpx.Request]) -> None:
    """GET /healthz returns ok for the compose healthcheck."""
    app = _build_app(monkeypatch, calls)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://gateway") as ac:
        resp = await ac.get("/healthz")
    assert resp.status_code == 200
    assert resp.text == "ok"


async def test_production_lifespan_without_injected_client() -> None:
    """生产路径回归：不注入 http_client 时 lifespan 不得崩溃。

    真实 compose 实跑曾暴露：lifespan 在 state 未挂 http 属性前直接访问
    ``app.state.http``，导致生产启动即 AttributeError 崩溃（测试注入路径掩盖）。
    """
    app = create_app()  # http_client=None，与容器内生产行为一致
    async with app.router.lifespan_context(app):
        assert app.state.http is not None
        client_ref = app.state.http
    # 关闭后置空
    assert app.state.http is None
    await client_ref.aclose()  # lifespan 已负责 aclose，此处幂等兜底


# ── ADR 0010: temp-password gate pass-through (segment 4) ────────────────────

MUST_CHANGE_SESSION = "sess_must_change"


def _must_change_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/internal/principal/assertion":
        body = _json_body(request)
        if body.get("session_id") == MUST_CHANGE_SESSION:
            return httpx.Response(
                403,
                json={"code": "AUTH_PASSWORD_CHANGE_REQUIRED", "message": "首次登录需修改临时密码"},
            )
        if body.get("session_id") == VALID_SESSION:
            # upstream hard failure must NOT turn into a 403
            return httpx.Response(500, json={"code": "INTERNAL_ERROR"})
        return httpx.Response(401, json={"code": "AUTH_UNAUTHORIZED"})
    return httpx.Response(404, json={})


async def test_must_change_password_returns_403_not_503(
    monkeypatch: pytest.MonkeyPatch, calls: list[httpx.Request]
) -> None:
    """Upstream 403 (temp password not replaced) passes through as 403."""
    app = _build_app(monkeypatch, calls, handler=_must_change_handler)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://gateway") as ac:
        resp = await ac.get(
            "/verify", headers={"Cookie": f"stockbot_session={MUST_CHANGE_SESSION}"}
        )
    assert resp.status_code == 403
    assert resp.json()["code"] == "AUTH_PASSWORD_CHANGE_REQUIRED"


async def test_upstream_500_still_fails_closed_503(
    monkeypatch: pytest.MonkeyPatch, calls: list[httpx.Request]
) -> None:
    """Only the explicit 403 verdict passes through; a 500 stays a 503."""
    app = _build_app(monkeypatch, calls, handler=_must_change_handler)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://gateway") as ac:
        resp = await ac.get("/verify", headers={"Cookie": f"stockbot_session={VALID_SESSION}"})
    assert resp.status_code == 503
    assert resp.json()["code"] == "UPSTREAM_UNAVAILABLE"


def _make_fake_jwt(iat: int, exp: int, tag: str) -> str:
    import base64

    hdr = base64.urlsafe_b64encode(b'{"alg":"RS256","typ":"JWT"}').decode().rstrip("=")
    payload = (
        base64.urlsafe_b64encode(json.dumps({"iat": iat, "exp": exp, "jti": tag}).encode())
        .decode()
        .rstrip("=")
    )
    return f"{hdr}.{payload}.sig"


async def test_assertion_cache_invalidates_on_wall_clock_jumps(
    monkeypatch: pytest.MonkeyPatch, calls: list[httpx.Request]
) -> None:
    """Wall-clock forward (past exp) or backward (before iat) jumps must invalidate cache."""
    import app.main as fa_main

    fake_wall = [1_800_000_000.0]
    fake_mono = [100.0]
    issued = [0]

    def _clock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/principal/assertion":
            issued[0] += 1
            now = int(fake_wall[0])
            tok = _make_fake_jwt(now, now + 60, f"tok-{issued[0]}")
            return httpx.Response(200, json={"assertion_token": tok, "expires_in": 60})
        return httpx.Response(404, json={})

    monkeypatch.setattr(fa_main.time, "time", lambda: fake_wall[0])
    monkeypatch.setattr(fa_main.time, "monotonic", lambda: fake_mono[0])

    app = _build_app(monkeypatch, calls, handler=_clock_handler)
    transport = ASGITransport(app=app)
    hdrs = {"Cookie": f"stockbot_session={VALID_SESSION}"}

    async with AsyncClient(transport=transport, base_url="http://gateway") as ac:
        r1 = await ac.get("/verify", headers=hdrs)
        assert r1.status_code == 200
        tok1 = r1.headers["x-principal-assertion"]

        # Normal 2s advance: cache hit (still tok1, no extra auth call)
        fake_wall[0] += 2.0
        fake_mono[0] += 2.0
        r2 = await ac.get("/verify", headers=hdrs)
        assert r2.headers["x-principal-assertion"] == tok1
        assert len(assertion_calls(calls)) == 1

        # Wall clock jumps BACKWARD 20s (before iat - 2s) while monotonic only +1s -> must re-mint!
        fake_wall[0] -= 20.0
        fake_mono[0] += 1.0
        r3 = await ac.get("/verify", headers=hdrs)
        tok3 = r3.headers["x-principal-assertion"]
        assert tok3 != tok1
        assert len(assertion_calls(calls)) == 2

        # Wall clock jumps FORWARD 70s (past exp - 5s) while monotonic only +1s -> must re-mint!
        fake_wall[0] += 70.0
        fake_mono[0] += 1.0
        r4 = await ac.get("/verify", headers=hdrs)
        tok4 = r4.headers["x-principal-assertion"]
        assert tok4 != tok3
        assert len(assertion_calls(calls)) == 3
