"""FastAPI route tests for `/api/v1/strategies` (auth guards, isolation, schema contract)."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock

import jwt
import pytest
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_cache, get_db
from app.api.v1 import router as api_v1_router
from app.config import settings
from app.core.auth.jwks import jwks_client
from app.schemas.strategy import (
    BacktestMetricPairOut,
    FunnelStageOut,
    RegimeSnapshotOut,
    StrategyBacktestOut,
    StrategyConfig,
    StrategyEvaluateOut,
    StrategyItemOut,
    StrategyListOut,
)
from app.services import strategy_engine, strategy_service


@pytest.fixture(scope="session")
def rsa_key_pair() -> tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048, backend=default_backend())
    return priv, priv.public_key(), "test-strategy-key-2026"


@pytest.fixture(autouse=True)
def _static_jwks(rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str]) -> None:
    _, pub, kid = rsa_key_pair
    jwks_client.set_static_key(kid, pub)


def _token(rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str], uid: str) -> str:
    priv, _, kid = rsa_key_pair
    now = int(time.time())
    payload = {
        "iss": settings.auth_issuer,
        "sub": uid,
        "aud": settings.auth_audience,
        "username": "strategy_user",
        "roles": ["researcher"],
        "permissions": [],
        "iat": now,
        "nbf": now,
        "exp": now + 60,
        "jti": f"ast_{uuid.uuid4().hex}",
        "session_id": f"sess_{uuid.uuid4().hex[:8]}",
    }
    return jwt.encode(payload, priv, algorithm="RS256", headers={"kid": kid, "typ": "JWT"})


@pytest.fixture
def app() -> FastAPI:
    app = FastAPI(title="Strategy API Test App")
    app.include_router(api_v1_router)

    class _DummyDb:
        pass

    class _DummyCache:
        async def get(self, _k: str) -> Any:
            return None

        async def set(self, _k: str, _v: Any, ttl: int | None = None) -> None:
            return None

    async def _override_db() -> Any:
        yield _DummyDb()

    async def _override_cache() -> Any:
        yield _DummyCache()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_cache] = _override_cache
    return app


def _headers(tok: str | None) -> dict[str, str]:
    return {"X-Principal-Assertion": tok} if tok else {}


async def test_list_strategies_unauthenticated_returns_templates(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured_uid: list[Any] = []

    async def _fake_list(_db: Any, uid: Any) -> StrategyListOut:
        captured_uid.append(uid)
        return StrategyListOut(items=list(strategy_engine.STRATEGY_TEMPLATES))

    monkeypatch.setattr(strategy_service, "list_strategies", _fake_list)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/strategies")

    assert resp.status_code == 200
    body = StrategyListOut.model_validate(resp.json())
    assert len(body.items) == 3
    assert all(it.is_template for it in body.items)
    assert captured_uid == [None]


async def test_strategy_crud_auth_and_owner_isolation(
    app: FastAPI,
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())
    tok_a = _token(rsa_key_pair, uid_a)
    tok_b = _token(rsa_key_pair, uid_b)

    saved_item = StrategyItemOut(
        id="42",
        name="我的 GARP 策略",
        description="自用策略",
        style_tag="GARP 质量",
        is_template=False,
        base_template_key="garp_quality",
        config=StrategyConfig(),
        updated_at=datetime.now(UTC),
    )

    async def _fake_create(_db: Any, user_id: Any, _payload: Any) -> StrategyItemOut:
        assert str(user_id) == uid_a
        return saved_item

    async def _fake_update(_db: Any, user_id: Any, sid: str, _payload: Any) -> StrategyItemOut:
        if sid.startswith("tpl:"):
            raise strategy_service.TemplateImmutableError("template immutable")
        if str(user_id) != uid_a:
            raise strategy_service.StrategyForbiddenError("forbidden")
        if sid != "42":
            raise strategy_service.StrategyNotFoundError("not found")
        return saved_item.model_copy(update={"name": "更新后策略"})

    async def _fake_delete(_db: Any, user_id: Any, sid: str) -> dict[str, object]:
        if sid.startswith("tpl:"):
            raise strategy_service.TemplateImmutableError("template immutable")
        if str(user_id) != uid_a:
            raise strategy_service.StrategyForbiddenError("forbidden")
        if sid != "42":
            raise strategy_service.StrategyNotFoundError("not found")
        return {"deleted": True, "id": sid}

    monkeypatch.setattr(strategy_service, "create_strategy", _fake_create)
    monkeypatch.setattr(strategy_service, "update_strategy", _fake_update)
    monkeypatch.setattr(strategy_service, "delete_strategy", _fake_delete)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Unauthenticated mutations -> 401
        assert (
            await client.post(
                "/api/v1/strategies",
                json={"name": "test", "config": StrategyConfig().model_dump()},
            )
        ).status_code == 401
        assert (
            await client.patch("/api/v1/strategies/42", json={"name": "x"})
        ).status_code == 401
        assert (await client.delete("/api/v1/strategies/42")).status_code == 401

        # Create -> 201
        r_create = await client.post(
            "/api/v1/strategies",
            headers=_headers(tok_a),
            json={"name": "我的 GARP 策略", "config": StrategyConfig().model_dump()},
        )
        assert r_create.status_code == 201
        assert StrategyItemOut.model_validate(r_create.json()).id == "42"

        # Template immutable -> 403
        assert (
            await client.patch(
                "/api/v1/strategies/tpl:garp_quality",
                headers=_headers(tok_a),
                json={"name": "hack"},
            )
        ).status_code == 403
        assert (
            await client.delete("/api/v1/strategies/tpl:garp_quality", headers=_headers(tok_a))
        ).status_code == 403

        # Other user -> 403
        assert (
            await client.patch(
                "/api/v1/strategies/42", headers=_headers(tok_b), json={"name": "steal"}
            )
        ).status_code == 403
        assert (
            await client.delete("/api/v1/strategies/42", headers=_headers(tok_b))
        ).status_code == 403

        # Missing ID -> 404
        assert (
            await client.patch(
                "/api/v1/strategies/999", headers=_headers(tok_a), json={"name": "none"}
            )
        ).status_code == 404

        # Owner update & delete -> 200
        r_upd = await client.patch(
            "/api/v1/strategies/42", headers=_headers(tok_a), json={"name": "更新后策略"}
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["name"] == "更新后策略"

        r_del = await client.delete("/api/v1/strategies/42", headers=_headers(tok_a))
        assert r_del.status_code == 200
        assert r_del.json() == {"deleted": True, "id": "42"}


async def test_evaluate_and_backtest_routes_validate_schema(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    eval_out = StrategyEvaluateOut(
        as_of=None,
        data_available=False,
        missing_reason="暂无可用截面行情与估值数据",
        regime=RegimeSnapshotOut(
            state="中性",
            available=False,
            duration_days=None,
            sentiment_pct=None,
            recommended_max_pos_pct=70.0,
            allocated_pos_pct=0.0,
            as_of=None,
        ),
        funnel=[
            FunnelStageOut(key="universe_all", label="全市场标的", count=0, ratio_pct=0.0, hint="")
        ],
        signals=[],
        industry_exposure=[],
        correlation_pairs=[],
        portfolio_vol_est_pct=None,
        concentration_hhi=None,
        cash_buffer_pct=100.0,
    )
    bt_out = StrategyBacktestOut(
        as_of=None,
        benchmark="000300.SH",
        window_from=None,
        window_to=None,
        oos_from=None,
        sample_count=0,
        insufficient_sample=True,
        missing_reason="样本不足",
        cagr_pct=BacktestMetricPairOut(),
        alpha_pct=BacktestMetricPairOut(),
        sharpe=BacktestMetricPairOut(),
        max_drawdown_pct=BacktestMetricPairOut(),
        win_rate_pct=BacktestMetricPairOut(),
        turnover_annual=None,
        equity_curve=[],
        monthly_returns=[],
        plateau=[],
        audit=[],
        cost_note=strategy_engine.BACKTEST_COST_NOTE,
    )

    monkeypatch.setattr(strategy_service, "evaluate_strategy", AsyncMock(return_value=eval_out))
    monkeypatch.setattr(strategy_service, "backtest_strategy", AsyncMock(return_value=bt_out))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r_eval = await client.post(
            "/api/v1/strategies/evaluate",
            json={"config": StrategyConfig().model_dump()},
        )
        assert r_eval.status_code == 200
        parsed_eval = StrategyEvaluateOut.model_validate(r_eval.json())
        assert parsed_eval.data_available is False

        r_bt = await client.post(
            "/api/v1/strategies/backtest",
            json={"config": StrategyConfig().model_dump(), "benchmark": "000300.SH"},
        )
        assert r_bt.status_code == 200
        parsed_bt = StrategyBacktestOut.model_validate(r_bt.json())
        assert parsed_bt.insufficient_sample is True
