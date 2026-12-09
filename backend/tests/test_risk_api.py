"""API & DB integration tests for /api/v1/risk."""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import date, timedelta
from typing import Any

import asyncpg
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.deps import get_cache, get_db
from app.api.v1 import router as api_v1_router
from app.config import settings
from app.core.auth.jwks import jwks_client
from app.core.redis import CacheClient
from app.models.index_daily import IndexDaily
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.models.watchlist import UserWatchlist, UserWatchlistItem

_DEFAULT_ASYNC = "postgresql+asyncpg://stock_user:stock_pass@localhost:5433/stock_bot_test"
ASYNC_URL = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL") or _DEFAULT_ASYNC
SYNC_URL = ASYNC_URL.replace("+asyncpg", "")


def _pg_reachable() -> bool:
    async def _go() -> bool:
        try:
            conn = await asyncpg.connect(SYNC_URL)
        except Exception:
            return False
        await conn.close()
        return True

    return asyncio.run(_go())


_PG_OK = _pg_reachable()
requires_pg = pytest.mark.skipif(
    not _PG_OK, reason=f"PostgreSQL unavailable at {SYNC_URL} (set TEST_DATABASE_URL)"
)


class _InMemoryCache(CacheClient):
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int | None = None) -> bool:
        self.store[key] = value
        return True

    async def delete(self, key: str) -> int:
        return 1 if self.store.pop(key, None) is not None else 0


@pytest.fixture(scope="session")
def rsa_key_pair() -> tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048, backend=default_backend())
    return priv, priv.public_key(), "test-risk-key-2026"


@pytest.fixture(autouse=True)
def _static_jwks(rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str]) -> None:
    _, pub, kid = rsa_key_pair
    jwks_client.set_static_key(kid, pub)


def _make_jwt(
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str], user_id: str
) -> str:
    priv, _pub, kid = rsa_key_pair
    now = int(time.time())
    payload = {
        "iss": settings.auth_issuer,
        "sub": user_id,
        "aud": settings.auth_audience,
        "username": f"user_{user_id[:8]}",
        "roles": [],
        "permissions": [],
        "iat": now,
        "nbf": now,
        "exp": now + 300,
        "jti": f"risk_{uuid.uuid4().hex}",
        "session_id": f"sess_{uuid.uuid4().hex[:8]}",
    }
    return jwt.encode(payload, priv, algorithm="RS256", headers={"kid": kid, "typ": "JWT"})


@pytest_asyncio.fixture
async def risk_app_session() -> AsyncGenerator[tuple[FastAPI, AsyncSession], None]:
    engine = create_async_engine(ASYNC_URL, echo=False)
    async with engine.connect() as conn:
        tx = await conn.begin()
        session = AsyncSession(bind=conn, expire_on_commit=False)

        # Monkeypatch commit -> flush so endpoint commits stay inside rollback tx
        session.commit = session.flush  # type: ignore[method-assign]

        app = FastAPI()
        app.include_router(api_v1_router)
        mem_cache = _InMemoryCache()

        async def _override_db() -> AsyncGenerator[AsyncSession, None]:
            yield session

        async def _override_cache() -> AsyncGenerator[CacheClient, None]:
            yield mem_cache

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_cache] = _override_cache

        try:
            yield app, session
        finally:
            await session.close()
            await tx.rollback()
            await engine.dispose()


async def _seed_stock_and_quotes(
    session: AsyncSession,
    symbol: str,
    name: str,
    industry: str,
    days: int = 35,
    base_price: float = 10.0,
) -> int:
    stock = Stock(
        exchange="Shanghai_Stocks",
        symbol=symbol,
        name=name,
        industry=industry,
        category="主板",
        asof=time.strftime("%Y-%m-%dT00:00:00+08:00"),  # type: ignore[arg-type]
    )
    from datetime import UTC, datetime

    stock.asof = datetime.now(UTC)
    session.add(stock)
    await session.flush()

    start = date(2026, 9, 1)
    q_rows = []
    for i in range(days):
        c = base_price * (1.0 + 0.01 * ((i % 5) - 2))
        q_rows.append(
            {
                "stock_id": stock.id,
                "trade_date": start + timedelta(days=i),
                "open": c,
                "high": c + 0.2,
                "low": c - 0.2,
                "close": c,
                "pre_close": c,
                "pct_chg": 0.5,
                "volume": 1_000_000,
                "amount": 50_000_000.0,
                "adj_factor": 1.0,
            }
        )
    await session.execute(insert(DailyQuote), q_rows)
    await session.flush()
    return stock.id


async def _seed_bench(session: AsyncSession, days: int = 35) -> None:
    start = date(2026, 9, 1)
    rows = []
    for i in range(days):
        c = 3500.0 * (1.0 + 0.008 * ((i % 5) - 2))
        rows.append(
            {
                "ts_code": "000300.SH",
                "trade_date": start + timedelta(days=i),
                "open": c,
                "high": c + 10.0,
                "low": c - 10.0,
                "close": c,
                "pre_close": c,
                "volume": 100_000_000.0,
                "amount": 10_000_000_000.0,
            }
        )
    # Avoid duplicate PK/UK if test DB already has 000300.SH for those dates
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    stmt = pg_insert(IndexDaily).values(rows).on_conflict_do_nothing(
        index_elements=["ts_code", "trade_date"]
    )
    await session.execute(stmt)
    await session.flush()


@pytest.mark.asyncio
async def test_risk_routes_registered_and_validation_without_pg(
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str],
) -> None:
    app = FastAPI()
    app.include_router(api_v1_router)

    async def _dummy_db() -> AsyncGenerator[Any, None]:
        yield None

    async def _dummy_cache() -> AsyncGenerator[CacheClient, None]:
        yield _InMemoryCache()

    app.dependency_overrides[get_db] = _dummy_db
    app.dependency_overrides[get_cache] = _dummy_cache

    paths = {getattr(r, "path", "") for r in app.routes}
    for expected in (
        "/api/v1/risk/portfolio",
        "/api/v1/risk/positions",
        "/api/v1/risk/positions/{symbol}",
        "/api/v1/risk/positions/import",
        "/api/v1/risk/dashboard",
        "/api/v1/risk/what-if",
        "/api/v1/risk/stress-test",
        "/api/v1/risk/systemic",
        "/api/v1/risk/rules",
        "/api/v1/risk/audit",
    ):
        assert expected in paths

    hdr = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, str(uuid.uuid4()))}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 401 without token
        r_unauth = await ac.get("/api/v1/risk/portfolio")
        assert r_unauth.status_code == 401

        # 422 on audit override without reason
        r_bad_audit = await ac.post(
            "/api/v1/risk/audit",
            json={
                "symbol": "600519",
                "rule_key": "stop_loss_breach",
                "rule_label": "三线止损击穿",
                "severity": "crit",
                "breach_detail": "跌破止损线",
                "action": "overridden",
                "reason": "",
            },
            headers=hdr,
        )
        assert r_bad_audit.status_code == 422

        # 422 on invalid custom stress shock (> -1)
        r_bad_stress = await ac.post(
            "/api/v1/risk/stress-test",
            json={"source": "portfolio", "index_shock_pct": 5.0},
            headers=hdr,
        )
        assert r_bad_stress.status_code == 422


@requires_pg
@pytest.mark.asyncio
async def test_risk_auth_required(
    risk_app_session: tuple[FastAPI, AsyncSession],
) -> None:
    app, _session = risk_app_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/api/v1/risk/portfolio")
        assert resp.status_code == 401


@requires_pg
@pytest.mark.asyncio
async def test_risk_portfolio_crud_and_isolation(
    risk_app_session: tuple[FastAPI, AsyncSession],
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str],
) -> None:
    app, _session = risk_app_session
    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())
    hdr_a = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, uid_a)}"}
    hdr_b = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, uid_b)}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Read-only empty portfolio
        r0 = await ac.get("/api/v1/risk/portfolio", headers=hdr_a)
        assert r0.status_code == 200
        assert r0.json()["id"] is None
        assert r0.json()["positions"] == []

        # Update portfolio meta
        r1 = await ac.put(
            "/api/v1/risk/portfolio",
            json={"name": "核心实盘", "cash": 200000.0, "peak_nav": 1000000.0},
            headers=hdr_a,
        )
        assert r1.status_code == 200
        assert r1.json()["name"] == "核心实盘"
        assert r1.json()["cash"] == 200000.0

        # Upsert position
        r2 = await ac.post(
            "/api/v1/risk/positions",
            json={"symbol": "600519", "shares": 200, "cost_price": 1500.0},
            headers=hdr_a,
        )
        assert r2.status_code == 201
        assert r2.json()["symbol"] == "600519"

        # Patch position
        r3 = await ac.patch(
            "/api/v1/risk/positions/600519",
            json={"shares": 300, "notes": "加仓"},
            headers=hdr_a,
        )
        assert r3.status_code == 200
        assert r3.json()["shares"] == 300.0
        assert r3.json()["notes"] == "加仓"

        # User B isolation
        rb = await ac.get("/api/v1/risk/portfolio", headers=hdr_b)
        assert rb.status_code == 200
        assert rb.json()["positions"] == []
        rb_del = await ac.delete("/api/v1/risk/positions/600519", headers=hdr_b)
        assert rb_del.status_code == 404

        # Delete by User A
        r4 = await ac.delete("/api/v1/risk/positions/600519", headers=hdr_a)
        assert r4.status_code == 200
        assert r4.json()["deleted"] is True


@requires_pg
@pytest.mark.asyncio
async def test_risk_dashboard_watchlist_fallback_and_portfolio_analytics(
    risk_app_session: tuple[FastAPI, AsyncSession],
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str],
) -> None:
    app, session = risk_app_session
    uid = uuid.uuid4()
    hdr = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, str(uid))}"}

    sym1, sym2 = "R90001", "R90002"
    await _seed_stock_and_quotes(session, sym1, "风控测试一", "银行", days=35, base_price=10.0)
    await _seed_stock_and_quotes(session, sym2, "风控测试二", "电子", days=35, base_price=20.0)
    await _seed_bench(session, days=35)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Both empty -> effective_source="empty", no 500
        d_empty = await ac.get("/api/v1/risk/dashboard", headers=hdr)
        assert d_empty.status_code == 200
        assert d_empty.json()["effective_source"] == "empty"

        # Seed watchlist -> fallback to watchlist
        wl = UserWatchlist(user_id=uid, name="默认自选", is_default=True)
        session.add(wl)
        await session.flush()
        session.add(UserWatchlistItem(watchlist_id=wl.id, symbol=sym1, sort_order=0))
        session.add(UserWatchlistItem(watchlist_id=wl.id, symbol=sym2, sort_order=1))
        await session.flush()

        d_wl = await ac.get("/api/v1/risk/dashboard?source=portfolio", headers=hdr)
        assert d_wl.status_code == 200
        body_wl = d_wl.json()
        assert body_wl["effective_source"] == "watchlist"
        assert len(body_wl["positions"]) == 2
        assert body_wl["kpis"]["insufficient_history"] is False
        assert body_wl["kpis"]["var_95_pct"] is not None

        # Import from watchlist into portfolio
        imp = await ac.post(
            "/api/v1/risk/positions/import",
            json={"from_watchlist": True, "replace": True, "cash": 100000.0},
            headers=hdr,
        )
        assert imp.status_code == 200
        assert len(imp.json()["positions"]) == 2

        d_pf = await ac.get("/api/v1/risk/dashboard?source=portfolio", headers=hdr)
        assert d_pf.status_code == 200
        assert d_pf.json()["effective_source"] == "portfolio"

        # What-if
        wf = await ac.post(
            "/api/v1/risk/what-if",
            json={"source": "portfolio", "symbol": sym2, "planned_amount_yuan": 200000.0},
            headers=hdr,
        )
        assert wf.status_code == 200
        assert wf.json()["symbol"] == sym2
        assert wf.json()["suggested_shares"] % 100 == 0

        # Stress tests
        st = await ac.get("/api/v1/risk/stress-test", headers=hdr)
        assert st.status_code == 200
        assert len(st.json()["scenarios"]) == 4

        cst = await ac.post(
            "/api/v1/risk/stress-test",
            json={"source": "portfolio", "index_shock_pct": -7.5},
            headers=hdr,
        )
        assert cst.status_code == 200
        assert cst.json()["key"] == "custom"

        # Systemic
        sys_resp = await ac.get("/api/v1/risk/systemic", headers=hdr)
        assert sys_resp.status_code == 200
        assert len(sys_resp.json()["playbooks"]) == 4


@requires_pg
@pytest.mark.asyncio
async def test_risk_rules_and_audit_validation(
    risk_app_session: tuple[FastAPI, AsyncSession],
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str],
) -> None:
    app, _session = risk_app_session
    uid = str(uuid.uuid4())
    hdr = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, uid)}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_get = await ac.get("/api/v1/risk/rules", headers=hdr)
        assert r_get.status_code == 200
        assert r_get.json()["single_position_cap_pct"] == 20.0

        r_put = await ac.put(
            "/api/v1/risk/rules",
            json={"single_position_cap_pct": 15.0, "vol_budget_pct": 24.0},
            headers=hdr,
        )
        assert r_put.status_code == 200
        assert r_put.json()["single_position_cap_pct"] == 15.0
        assert r_put.json()["vol_budget_pct"] == 24.0

        # Overridden without reason -> 422
        a_bad = await ac.post(
            "/api/v1/risk/audit",
            json={
                "symbol": "600519",
                "rule_key": "stop_loss_breach",
                "rule_label": "三线止损击穿",
                "severity": "crit",
                "breach_detail": "跌破止损线",
                "action": "overridden",
                "reason": "   ",
            },
            headers=hdr,
        )
        assert a_bad.status_code == 422

        # Overridden with reason -> 201
        a_ok = await ac.post(
            "/api/v1/risk/audit",
            json={
                "symbol": "600519",
                "rule_key": "stop_loss_breach",
                "rule_label": "三线止损击穿",
                "severity": "crit",
                "breach_detail": "跌破止损线",
                "action": "overridden",
                "reason": "等待明日盘中反抽确认",
                "trigger_price": 1500.0,
            },
            headers=hdr,
        )
        assert a_ok.status_code == 201

        a_list = await ac.get("/api/v1/risk/audit", headers=hdr)
        assert a_list.status_code == 200
        assert a_list.json()["total_overrides_90d"] == 1
        assert len(a_list.json()["items"]) == 1
