"""API & DB integration tests + mocked FastAPI contract tests for /api/v1/risk."""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.deps import get_cache, get_db, get_read_db
from app.api.v1 import router as api_v1_router
from app.config import settings
from app.core.auth.jwks import jwks_client
from app.core.redis import CacheClient
from app.main import create_app
from app.models.index_daily import IndexDaily
from app.models.quote import DailyQuote
from app.models.risk import RiskAuditLog, RiskPortfolio, RiskPosition
from app.models.stock import Stock
from app.models.watchlist import UserWatchlist, UserWatchlistItem
from app.schemas import risk as sr
from app.services import company_analytics, red_flag_service
from app.services import risk_analytics as ra
from app.services import risk_service as rsvc
from app.services.risk import dashboard_service as risk_dash_svc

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


def _make_jwt(rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str], user_id: str) -> str:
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


def _build_mock_app() -> FastAPI:
    app = FastAPI()
    app.include_router(api_v1_router)
    dummy_db = AsyncMock(spec=AsyncSession)
    dummy_db.commit = AsyncMock()

    async def _override_db() -> AsyncGenerator[Any, None]:
        yield dummy_db

    async def _override_cache() -> AsyncGenerator[CacheClient, None]:
        yield _InMemoryCache()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_read_db] = _override_db
    app.dependency_overrides[get_cache] = _override_cache
    return app


# ── Non-PG Mocked FastAPI Contract Tests (All 14 Endpoints) ──────────────────


@pytest.mark.asyncio
async def test_risk_all_14_endpoints_contract_mocked(
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str],
) -> None:
    app = _build_mock_app()
    uid = str(uuid.uuid4())
    hdr = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, uid)}"}
    now = datetime.now(UTC)
    today = date(2026, 12, 9)

    sample_pos = sr.RiskPositionRecordOut(
        id=str(uuid.uuid4()),
        symbol="600519",
        name="贵州茅台",
        shares=200.0,
        cost_price=1500.0,
        fixed_stop_pct=8.0,
        atr_multiplier=2.0,
        custom_stop_price=None,
        notes="核心",
        updated_at=now,
    )
    sample_pf = sr.RiskPortfolioOut(
        id=str(uuid.uuid4()),
        name="主组合",
        cash=100000.0,
        peak_nav=500000.0,
        positions=[sample_pos],
    )
    sample_tiers = [
        sr.DrawdownTierSchema(
            level=t.level,  # type: ignore[arg-type]
            label=t.label,
            min_dd=t.min_dd,
            max_dd=t.max_dd,
            max_pos_pct=t.max_pos_pct,
            single_cap_pct=t.single_cap_pct,
            atr_mult_override=t.atr_mult_override,
            desc=t.desc,
        )
        for t in ra.DEFAULT_DRAWDOWN_TIERS
    ]
    sample_dash = sr.RiskDashboardOut(
        as_of=today,
        requested_source="portfolio",
        effective_source="portfolio",
        window_days=250,
        sample_days=60,
        portfolio_meta=sr.RiskPortfolioMetaOut(
            id=sample_pf.id,
            name="主组合",
            total_nav=400000.0,
            market_value=300000.0,
            cash=100000.0,
            position_pct=75.0,
            peak_nav=500000.0,
            current_drawdown_pct=-20.0,
            recovery_needed_pct=25.0,
            position_count=1,
        ),
        glidepath=sr.RiskGlidepathOut(
            current_tier="halt",
            current_tier_label="红区 · 熔断",
            max_position_pct=0.0,
            single_cap_pct=0.0,
            overweight_pct=75.0,
            tiers=sample_tiers,
        ),
        kpis=sr.RiskKpisOut(
            risk_budget_used_pct=45.0,
            annualized_vol_pct=12.6,
            vol_budget_pct=28.0,
            var_95_yuan=8000.0,
            var_95_pct=2.0,
            cvar_95_yuan=10000.0,
            cvar_95_pct=2.5,
            var_99_yuan=12000.0,
            var_99_pct=3.0,
            portfolio_beta=0.95,
            effective_n=1.0,
            weighted_dtl_days=0.5,
            override_count_90d=1,
            override_cost_90d_yuan=-1200.0,
            insufficient_history=False,
            missing_reason=None,
        ),
        market_regime=sr.RiskMarketRegimeOut(
            state="中性", since=today, streak_days=5, sentiment_pctile=50.0, available=True
        ),
        breaches=[
            sr.RiskBreachOut(
                id="position_cap_breach:600519",
                rule_key="position_cap_breach",
                rule_label="单票仓位超限",
                severity="crit",
                symbol="600519",
                name="贵州茅台",
                detail="占比超限",
                suggestion="减仓",
                trigger_price=1500.0,
                resolved_action=None,
            )
        ],
        underwater_series=[
            sr.UnderwaterPointOut(trade_date=today, nav_index=1.0, drawdown_pct=-20.0)
        ],
        positions=[
            sr.RiskPositionAnalyticsOut(
                symbol="600519",
                name="贵州茅台",
                exchange="Shanghai_Stocks",
                sw_l1="食品饮料",
                shares=200.0,
                cost_price=1500.0,
                latest_price=1500.0,
                market_value=300000.0,
                pnl_yuan=0.0,
                pnl_pct=0.0,
                weight_pct=75.0,
                cap_pct=0.0,
                atr_20=30.0,
                atr_pct=2.0,
                ma20=1490.0,
                fixed_stop_pct=8.0,
                atr_multiplier=2.0,
                fixed_stop_price=1380.0,
                atr_stop_price=1440.0,
                tech_stop_price=1452.75,
                custom_stop_price=None,
                effective_stop_price=1452.75,
                stop_source="ma20",
                stop_buffer_pct=3.15,
                max_stop_loss_yuan=9450.0,
                mcr_pct=100.0,
                beta=0.95,
                dtl_days=0.5,
                sample_days=60,
                red_flags=[sr.RedFlagOut(level="warn", code="pledge", label="高质押 32.0%")],
            )
        ],
        sector_exposures=[
            sr.SectorExposureOut(
                sector="食品饮料", weight_pct=75.0, cap_pct=30.0, breached=True, symbols=["600519"]
            )
        ],
        correlation=sr.CorrelationMatrixOut(
            symbols=["600519"],
            names=["贵州茅台"],
            matrix=[[1.0]],
            high_corr_pairs=[],
            window_days=60,
        ),
        unavailable_notes=[],
    )
    sample_what_if = sr.WhatIfOut(
        symbol="300750",
        name="宁德时代",
        latest_price=200.0,
        planned_amount_yuan=50000.0,
        planned_shares=200,
        atr_20=5.0,
        atr_stop_price=190.0,
        atr_suggested_amount_yuan=40000.0,
        atr_suggested_shares=200,
        risk_per_share=10.0,
        planned_risk_yuan=2000.0,
        risk_budget_yuan=4000.0,
        pre_weight_pct=0.0,
        post_weight_pct=12.5,
        single_cap_pct=20.0,
        sector="电力设备",
        pre_sector_pct=0.0,
        post_sector_pct=12.5,
        sector_cap_pct=30.0,
        pre_var_95_yuan=8000.0,
        post_var_95_yuan=8500.0,
        var_delta_yuan=500.0,
        max_corr_symbol="600519",
        max_corr_name="贵州茅台",
        max_corr_value=0.35,
        verdict="pass",
        checks=[
            sr.WhatIfCheckOut(
                key="single_position_cap", label="单票上限", status="pass", detail="OK"
            )
        ],
        missing_reason=None,
    )
    sample_scenario = sr.StressScenarioOut(
        key="hs300_drop5",
        name="沪深300 单日暴跌 -5%",
        description="指数冲击",
        index_shock_pct=-5.0,
        estimated_pnl_yuan=-14250.0,
        estimated_pnl_pct=-3.56,
        post_nav=385750.0,
        post_drawdown_pct=-22.85,
        post_tier="halt",
        post_tier_label="红区 · 熔断",
        top_impacts=[
            sr.StressPositionImpactOut(
                symbol="600519", name="贵州茅台", beta=0.95, shock_pct=-4.75, pnl_yuan=-14250.0
            )
        ],
    )
    sample_stress = sr.StressTestOut(
        as_of=today,
        source="portfolio",
        total_nav=400000.0,
        scenarios=[sample_scenario],
        unavailable_notes=[],
    )
    sample_systemic = sr.SystemicRiskOut(
        as_of=today,
        market_regime=sr.SystemicMarketRegimeOut(
            state="中性", label="中性震荡", since=today, streak_days=5, available=True
        ),
        sentiment=sr.SystemicSentimentOut(percentile=55.0, state="中性", available=True),
        liquidity=sr.SystemicLiquidityOut(
            turnover_yi=9500.0,
            turnover_pctile=60.0,
            limit_down_count=5,
            limit_up_count=45,
            broken_rate=22.0,
            available=True,
        ),
        black_swan_events=[
            sr.BlackSwanEventOut(
                id="1",
                date=today.isoformat(),
                severity="warn",
                title="风险提示",
                symbol=None,
                name=None,
                detail="详情",
                category="公告",
            )
        ],
        recommended_playbook_key="normal",
        playbooks=[
            sr.PlaybookOut(
                key="normal",
                title="常态纪律",
                subtitle="中性期",
                trigger_desc="回撤 > -5%",
                max_position_pct=90.0,
                checklist=[
                    sr.PlaybookChecklistItemOut(
                        id="c1", label="检查", action="执行", priority="high"
                    )
                ],
            )
        ],
    )
    sample_rules = sr.RiskRuleConfigOut(id=str(uuid.uuid4()), updated_at=now)
    sample_audit_log = sr.RiskAuditLogOut(
        id="1",
        created_at=now,
        rule_key="stop_loss_breach",
        rule_label="三线止损击穿",
        symbol="600519",
        name="贵州茅台",
        action="override",
        reason="等待反抽",
        trigger_price=1500.0,
        price_5d=1480.0,
        price_10d=1460.0,
        impact_5d_yuan=-4000.0,
        impact_10d_yuan=-8000.0,
        override_cost_yuan=-8000.0,
    )
    sample_audit_summary = sr.RiskAuditSummaryOut(
        window_days=90,
        override_count_90d=1,
        executed_count_90d=0,
        override_cost_90d_yuan=-8000.0,
        logs=[sample_audit_log],
    )

    with (
        patch.object(rsvc, "get_portfolio_readonly", AsyncMock(return_value=sample_pf)),
        patch.object(rsvc, "update_portfolio", AsyncMock(return_value=sample_pf)),
        patch.object(rsvc, "upsert_position", AsyncMock(return_value=sample_pos)),
        patch.object(rsvc, "patch_position", AsyncMock(return_value=sample_pos)),
        patch.object(rsvc, "delete_position", AsyncMock(return_value=True)),
        patch.object(rsvc, "import_positions", AsyncMock(return_value=sample_pf)),
        patch.object(rsvc, "get_dashboard", AsyncMock(return_value=sample_dash)),
        patch.object(rsvc, "evaluate_what_if", AsyncMock(return_value=sample_what_if)),
        patch.object(rsvc, "run_stress_tests", AsyncMock(return_value=sample_stress)),
        patch.object(rsvc, "run_custom_stress", AsyncMock(return_value=sample_scenario)),
        patch.object(rsvc, "get_systemic_risk", AsyncMock(return_value=sample_systemic)),
        patch.object(rsvc, "get_rules_out", AsyncMock(return_value=sample_rules)),
        patch.object(rsvc, "update_rules", AsyncMock(return_value=sample_rules)),
        patch.object(rsvc, "list_audit_logs", AsyncMock(return_value=sample_audit_summary)),
        patch.object(rsvc, "create_audit_log", AsyncMock(return_value=sample_audit_log)),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # 1-6: Portfolio & Positions
            r1 = await ac.get("/api/v1/risk/portfolio", headers=hdr)
            assert r1.status_code == 200
            assert set(r1.json()["positions"][0].keys()) >= {
                "id",
                "symbol",
                "name",
                "shares",
                "cost_price",
                "fixed_stop_pct",
                "atr_multiplier",
                "custom_stop_price",
                "notes",
                "updated_at",
            }

            r2 = await ac.put("/api/v1/risk/portfolio", json={"cash": 100000.0}, headers=hdr)
            assert r2.status_code == 200

            r3 = await ac.post(
                "/api/v1/risk/positions",
                json={"symbol": "600519", "shares": 200, "cost_price": 1500.0},
                headers=hdr,
            )
            assert r3.status_code == 201

            r4 = await ac.patch("/api/v1/risk/positions/600519", json={"shares": 200}, headers=hdr)
            assert r4.status_code == 200

            r5 = await ac.delete("/api/v1/risk/positions/600519", headers=hdr)
            assert r5.status_code == 200 and r5.json()["deleted"] is True

            r6 = await ac.post(
                "/api/v1/risk/positions/import",
                json={"from_watchlist": True, "replace": True},
                headers=hdr,
            )
            assert r6.status_code == 200

            # 7: Dashboard exact keys
            r7 = await ac.get("/api/v1/risk/dashboard", headers=hdr)
            assert r7.status_code == 200
            dj = r7.json()
            assert set(dj["portfolio_meta"].keys()) == {
                "id",
                "name",
                "total_nav",
                "market_value",
                "cash",
                "position_pct",
                "peak_nav",
                "current_drawdown_pct",
                "recovery_needed_pct",
                "position_count",
            }
            assert set(dj["glidepath"].keys()) == {
                "current_tier",
                "current_tier_label",
                "max_position_pct",
                "single_cap_pct",
                "overweight_pct",
                "tiers",
            }
            assert dj["glidepath"]["tiers"][0]["level"] == "normal"
            assert set(dj["kpis"].keys()) == {
                "risk_budget_used_pct",
                "annualized_vol_pct",
                "vol_budget_pct",
                "var_95_yuan",
                "var_95_pct",
                "cvar_95_yuan",
                "cvar_95_pct",
                "var_99_yuan",
                "var_99_pct",
                "portfolio_beta",
                "effective_n",
                "weighted_dtl_days",
                "override_count_90d",
                "override_cost_90d_yuan",
                "insufficient_history",
                "missing_reason",
            }
            assert set(dj["market_regime"].keys()) == {
                "state",
                "since",
                "streak_days",
                "sentiment_pctile",
                "available",
            }
            assert set(dj["breaches"][0].keys()) == {
                "id",
                "rule_key",
                "rule_label",
                "severity",
                "symbol",
                "name",
                "detail",
                "suggestion",
                "trigger_price",
                "resolved_action",
            }
            assert set(dj["underwater_series"][0].keys()) == {
                "trade_date",
                "nav_index",
                "drawdown_pct",
            }
            assert set(dj["positions"][0].keys()) >= {
                "symbol",
                "name",
                "exchange",
                "sw_l1",
                "shares",
                "cost_price",
                "latest_price",
                "market_value",
                "pnl_yuan",
                "pnl_pct",
                "weight_pct",
                "cap_pct",
                "atr_20",
                "atr_pct",
                "ma20",
                "fixed_stop_pct",
                "atr_multiplier",
                "fixed_stop_price",
                "atr_stop_price",
                "tech_stop_price",
                "custom_stop_price",
                "effective_stop_price",
                "stop_source",
                "stop_buffer_pct",
                "max_stop_loss_yuan",
                "mcr_pct",
                "beta",
                "dtl_days",
                "sample_days",
                "red_flags",
            }
            assert dj["positions"][0]["stop_source"] == "ma20"
            assert set(dj["positions"][0]["red_flags"][0].keys()) == {"level", "code", "label"}
            assert set(dj["sector_exposures"][0].keys()) == {
                "sector",
                "weight_pct",
                "cap_pct",
                "breached",
                "symbols",
            }
            assert set(dj["correlation"].keys()) == {
                "symbols",
                "names",
                "matrix",
                "high_corr_pairs",
                "window_days",
            }

            # 8: What-if
            r8 = await ac.post(
                "/api/v1/risk/what-if",
                json={"source": "portfolio", "symbol": "300750", "planned_amount_yuan": 50000},
                headers=hdr,
            )
            assert r8.status_code == 200
            assert set(r8.json().keys()) >= {
                "symbol",
                "name",
                "latest_price",
                "planned_amount_yuan",
                "planned_shares",
                "atr_20",
                "atr_stop_price",
                "atr_suggested_amount_yuan",
                "atr_suggested_shares",
                "risk_per_share",
                "planned_risk_yuan",
                "risk_budget_yuan",
                "pre_weight_pct",
                "post_weight_pct",
                "single_cap_pct",
                "sector",
                "pre_sector_pct",
                "post_sector_pct",
                "sector_cap_pct",
                "pre_var_95_yuan",
                "post_var_95_yuan",
                "var_delta_yuan",
                "max_corr_symbol",
                "max_corr_name",
                "max_corr_value",
                "verdict",
                "checks",
                "missing_reason",
            }

            # 9-10: Stress Test
            r9 = await ac.get("/api/v1/risk/stress-test", headers=hdr)
            assert r9.status_code == 200
            assert set(r9.json().keys()) == {
                "as_of",
                "source",
                "total_nav",
                "scenarios",
                "unavailable_notes",
            }
            assert set(r9.json()["scenarios"][0].keys()) == {
                "key",
                "name",
                "description",
                "index_shock_pct",
                "estimated_pnl_yuan",
                "estimated_pnl_pct",
                "post_nav",
                "post_drawdown_pct",
                "post_tier",
                "post_tier_label",
                "top_impacts",
            }

            r10 = await ac.post(
                "/api/v1/risk/stress-test",
                json={"source": "portfolio", "index_shock_pct": -7.5},
                headers=hdr,
            )
            assert r10.status_code == 200

            # 11: Systemic
            r11 = await ac.get("/api/v1/risk/systemic", headers=hdr)
            assert r11.status_code == 200
            assert set(r11.json().keys()) == {
                "as_of",
                "market_regime",
                "sentiment",
                "liquidity",
                "black_swan_events",
                "recommended_playbook_key",
                "playbooks",
            }

            # 12: Rules
            r12 = await ac.get("/api/v1/risk/rules", headers=hdr)
            assert r12.status_code == 200
            assert set(r12.json().keys()) == {
                "id",
                "max_single_position_pct",
                "max_sector_pct",
                "dd_warn_pct",
                "dd_defense_pct",
                "dd_halt_pct",
                "default_fixed_stop_pct",
                "default_atr_multiplier",
                "corr_warn_threshold",
                "min_dtl_days_warn",
                "vol_budget_pct",
                "enforce_hard_block",
                "enable_unlock_alert",
                "enable_regulatory_alert",
                "updated_at",
            }
            r12_put = await ac.put(
                "/api/v1/risk/rules", json={"max_single_position_pct": 15.0}, headers=hdr
            )
            assert r12_put.status_code == 200

            # 13-14: Audit
            r13 = await ac.get("/api/v1/risk/audit", headers=hdr)
            assert r13.status_code == 200
            assert set(r13.json().keys()) == {
                "window_days",
                "override_count_90d",
                "executed_count_90d",
                "override_cost_90d_yuan",
                "logs",
            }
            assert set(r13.json()["logs"][0].keys()) == {
                "id",
                "created_at",
                "rule_key",
                "rule_label",
                "symbol",
                "name",
                "action",
                "reason",
                "trigger_price",
                "price_5d",
                "price_10d",
                "impact_5d_yuan",
                "impact_10d_yuan",
                "override_cost_yuan",
            }

            r14 = await ac.post(
                "/api/v1/risk/audit",
                json={
                    "symbol": "600519",
                    "rule_key": "stop_loss_breach",
                    "rule_label": "三线止损击穿",
                    "action": "override",
                    "reason": "等待反抽",
                    "trigger_price": 1500.0,
                },
                headers=hdr,
            )
            assert r14.status_code == 201


@pytest.mark.asyncio
async def test_risk_validation_401_and_422_without_pg(
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str],
) -> None:
    app = _build_mock_app()
    hdr = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, str(uuid.uuid4()))}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_unauth = await ac.get("/api/v1/risk/portfolio")
        assert r_unauth.status_code == 401

        r_bad_audit = await ac.post(
            "/api/v1/risk/audit",
            json={
                "symbol": "600519",
                "rule_key": "stop_loss_breach",
                "rule_label": "三线止损击穿",
                "action": "override",
                "reason": "   ",
            },
            headers=hdr,
        )
        assert r_bad_audit.status_code == 422

        r_bad_stress = await ac.post(
            "/api/v1/risk/stress-test",
            json={"source": "portfolio", "index_shock_pct": 5.0},
            headers=hdr,
        )
        assert r_bad_stress.status_code == 422


@pytest.mark.asyncio
async def test_import_positions_empty_watchlist_wipe_guard() -> None:
    db = AsyncMock(spec=AsyncSession)
    uid = uuid.uuid4()
    pf = RiskPortfolio(id=uuid.uuid4(), user_id=uid, name="主组合", cash=0.0, is_default=True)
    pf.positions = [
        RiskPosition(
            id=uuid.uuid4(),
            portfolio_id=pf.id,
            symbol="600519",
            shares=100.0,
            cost_price=1500.0,
        )
    ]

    with (
        patch.object(rsvc, "_get_or_create_portfolio", AsyncMock(return_value=pf)),
        patch.object(rsvc, "_load_watchlist_symbols", AsyncMock(return_value=[])),
        patch.object(rsvc, "get_rules", AsyncMock(return_value=(ra.RiskRules(), None, None))),
        patch.object(rsvc, "_load_stock_names", AsyncMock(return_value={"600519": "贵州茅台"})),
    ):
        out = await rsvc.import_positions(
            db,
            uid,
            sr.RiskPositionImportIn(positions=[], replace=True, from_watchlist=True),
        )
        # db.execute(delete(...)) must NOT have been called when items_to_upsert is empty
        db.execute.assert_not_awaited()
        assert len(out.positions) == 1
        assert out.positions[0].symbol == "600519"


@pytest.mark.asyncio
async def test_audit_5d_10d_override_cost_calculation() -> None:
    trig_dt = date(2026, 11, 1)
    row = RiskAuditLog(
        id=42,
        user_id=uuid.uuid4(),
        portfolio_id=None,
        symbol="600519",
        rule_key="stop_loss_breach",
        rule_label="三线止损击穿",
        severity="crit",
        breach_detail="跌破止损",
        action="overridden",
        reason="等待反抽",
        trigger_price=100.0,
        trigger_date=trig_dt,
        created_at=datetime.now(UTC),
    )
    # 12 trading days after trig_dt: 5th day = 95.0, 10th day = 90.0
    series = {"600519": [(trig_dt + timedelta(days=i + 1), 100.0 - (i + 1)) for i in range(12)]}
    out = rsvc._audit_to_out(
        row,
        names={"600519": "贵州茅台"},
        quote_series=series,
        latest_px={"600519": 88.0},
        shares_by_sym={"600519": 200.0},
    )
    assert out.action == "override"
    assert out.price_5d == 95.0
    assert out.price_10d == 90.0
    assert out.impact_5d_yuan == -1000.0
    assert out.impact_10d_yuan == -2000.0
    assert out.override_cost_yuan == -2000.0


# ── Real PostgreSQL Integration Tests ────────────────────────────────────────


@pytest_asyncio.fixture
async def risk_app_session() -> AsyncGenerator[tuple[FastAPI, AsyncSession], None]:
    engine = create_async_engine(ASYNC_URL, echo=False)
    async with engine.connect() as conn:
        tx = await conn.begin()
        session = AsyncSession(bind=conn, expire_on_commit=False)
        session.commit = session.flush  # type: ignore[method-assign]

        app = FastAPI()
        app.include_router(api_v1_router)
        mem_cache = _InMemoryCache()

        async def _override_db() -> AsyncGenerator[AsyncSession, None]:
            yield session

        async def _override_cache() -> AsyncGenerator[CacheClient, None]:
            yield mem_cache

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_read_db] = _override_db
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
        asof=datetime.now(UTC),
    )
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
    stmt = (
        pg_insert(IndexDaily)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["ts_code", "trade_date"])
    )
    await session.execute(stmt)
    await session.flush()


@requires_pg
@pytest.mark.asyncio
async def test_risk_portfolio_crud_and_isolation_pg(
    risk_app_session: tuple[FastAPI, AsyncSession],
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str],
) -> None:
    app, _session = risk_app_session
    uid_a = str(uuid.uuid4())
    uid_b = str(uuid.uuid4())
    hdr_a = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, uid_a)}"}
    hdr_b = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, uid_b)}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r0 = await ac.get("/api/v1/risk/portfolio", headers=hdr_a)
        assert r0.status_code == 200
        assert r0.json()["id"] is None

        r1 = await ac.put(
            "/api/v1/risk/portfolio",
            json={"name": "核心实盘", "cash": 200000.0, "peak_nav": 1000000.0},
            headers=hdr_a,
        )
        assert r1.status_code == 200

        r2 = await ac.post(
            "/api/v1/risk/positions",
            json={"symbol": "600519", "shares": 200, "cost_price": 1500.0},
            headers=hdr_a,
        )
        assert r2.status_code == 201

        rb = await ac.get("/api/v1/risk/portfolio", headers=hdr_b)
        assert rb.status_code == 200 and rb.json()["positions"] == []

        r4 = await ac.delete("/api/v1/risk/positions/600519", headers=hdr_a)
        assert r4.status_code == 200 and r4.json()["deleted"] is True


@requires_pg
@pytest.mark.asyncio
async def test_risk_dashboard_and_audit_pg(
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

    wl = UserWatchlist(user_id=uid, name="默认自选", is_default=True)
    session.add(wl)
    await session.flush()
    session.add(UserWatchlistItem(watchlist_id=wl.id, symbol=sym1, sort_order=0))
    session.add(UserWatchlistItem(watchlist_id=wl.id, symbol=sym2, sort_order=1))
    await session.flush()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        d_wl = await ac.get("/api/v1/risk/dashboard?source=portfolio", headers=hdr)
        assert d_wl.status_code == 200
        assert d_wl.json()["effective_source"] == "watchlist"
        assert d_wl.json()["kpis"]["insufficient_history"] is False


# ── Cache HIT/MISS, Red-Flag SSOT Parity, and Server-Timing Tests ────────────


@pytest.mark.asyncio
async def test_risk_dashboard_cache_hit_miss_and_mutation_invalidation(
    rsa_key_pair: tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey, str],
) -> None:
    app = FastAPI()
    app.include_router(api_v1_router)
    dummy_db = AsyncMock(spec=AsyncSession)
    dummy_db.commit = AsyncMock()
    shared_cache = _InMemoryCache()

    async def _override_db() -> AsyncGenerator[Any, None]:
        yield dummy_db

    async def _override_cache() -> AsyncGenerator[CacheClient, None]:
        yield shared_cache

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_read_db] = _override_db
    app.dependency_overrides[get_cache] = _override_cache

    uid = str(uuid.uuid4())
    hdr = {"Authorization": f"Bearer {_make_jwt(rsa_key_pair, uid)}"}
    sample_pf = sr.RiskPortfolioOut(
        id=str(uuid.uuid4()), name="主组合", cash=100000.0, peak_nav=500000.0, positions=[]
    )
    sample_pos = sr.RiskPositionRecordOut(
        id=str(uuid.uuid4()),
        symbol="600519",
        name="贵州茅台",
        shares=100.0,
        cost_price=1500.0,
        fixed_stop_pct=8.0,
        atr_multiplier=2.0,
        custom_stop_price=None,
        notes=None,
        updated_at=datetime.now(UTC),
    )
    empty_res = ra.compute_portfolio_risk(
        positions=[], cash=100000.0, peak_nav=500000.0, bench_quotes=(), rules=ra.RiskRules()
    )
    empty_audit = sr.RiskAuditSummaryOut(
        window_days=90,
        override_count_90d=0,
        executed_count_90d=0,
        override_cost_90d_yuan=0.0,
        logs=[],
    )
    resolve_mock = AsyncMock(return_value=("empty", sample_pf, ra.RiskRules(), empty_res, []))
    # Mock DB execute for resolved_rows query in get_dashboard
    dummy_exec_res = MagicMock()
    dummy_exec_res.scalars.return_value.all.return_value = []
    dummy_db.execute = AsyncMock(return_value=dummy_exec_res)

    with (
        patch.object(risk_dash_svc, "_resolve_positions_and_analytics", resolve_mock),
        patch.object(risk_dash_svc, "list_audit_logs", AsyncMock(return_value=empty_audit)),
        patch.object(rsvc, "upsert_position", AsyncMock(return_value=sample_pos)),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r1 = await ac.get("/api/v1/risk/dashboard?source=portfolio&window=250", headers=hdr)
            assert r1.status_code == 200
            assert r1.headers.get("X-Cache") == "MISS"
            assert resolve_mock.await_count == 1

            r2 = await ac.get("/api/v1/risk/dashboard?source=portfolio&window=250", headers=hdr)
            assert r2.status_code == 200
            assert r2.headers.get("X-Cache") == "HIT"
            assert resolve_mock.await_count == 1

            r_mut = await ac.post(
                "/api/v1/risk/positions",
                json={"symbol": "600519", "shares": 100, "cost_price": 1500.0},
                headers=hdr,
            )
            assert r_mut.status_code == 201

            r3 = await ac.get("/api/v1/risk/dashboard?source=portfolio&window=250", headers=hdr)
            assert r3.status_code == 200
            assert r3.headers.get("X-Cache") == "MISS"
            assert resolve_mock.await_count == 2


def test_red_flag_service_threshold_parity_with_company_analytics() -> None:
    # Pledge: 16% -> warn (medium=1, high=0); 32% -> crit (high=1, medium=0)
    assert red_flag_service.classify_pledge_level(14.9) is None
    assert red_flag_service.classify_pledge_level(16.0) == "warn"
    assert red_flag_service.classify_pledge_level(32.0) == "crit"
    assert company_analytics.count_screener_red_flags(
        is_financial=True,
        ocf_to_net_profit=None,
        debt_to_asset=None,
        upcoming_float_90d_ratio=None,
        pledge_ratio_pct=16.0,
    ) == (0, 1)
    assert company_analytics.count_screener_red_flags(
        is_financial=True,
        ocf_to_net_profit=None,
        debt_to_asset=None,
        upcoming_float_90d_ratio=None,
        pledge_ratio_pct=32.0,
    ) == (1, 0)

    # Unlock 90d: 2% -> warn (medium=1, high=0); 6% -> crit (high=1, medium=0)
    assert red_flag_service.classify_unlock_level(1.4) is None
    assert red_flag_service.classify_unlock_level(2.0) == "warn"
    assert red_flag_service.classify_unlock_level(6.0) == "crit"
    assert company_analytics.count_screener_red_flags(
        is_financial=True,
        ocf_to_net_profit=None,
        debt_to_asset=None,
        upcoming_float_90d_ratio=2.0,
    ) == (0, 1)
    assert company_analytics.count_screener_red_flags(
        is_financial=True,
        ocf_to_net_profit=None,
        debt_to_asset=None,
        upcoming_float_90d_ratio=6.0,
    ) == (1, 0)


@pytest.mark.asyncio
async def test_server_timing_header_on_create_app() -> None:
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/health")
        assert resp.status_code == 200
        st = resp.headers.get("Server-Timing", "")
        assert "app;dur=" in st
