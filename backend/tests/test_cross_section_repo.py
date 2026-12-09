"""Unit tests for cross_section_repo, stock_features materialization, and strategy splits."""

from __future__ import annotations

import math
import subprocess
import sys
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.dialects import postgresql

from app.repositories import cross_section_repo
from app.scheduler import jobs
from app.services import (
    feature_service,
    strategy_backtest,
    strategy_engine,
    strategy_service,
    strategy_templates,
)


class _FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> _FakeResult:
        return self

    def all(self) -> list[Any]:
        return self._rows


class _RecordingSession:
    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.executed: list[tuple[Any, Any]] = []

    async def execute(self, stmt: Any, params: Any = None) -> _FakeResult:
        self.executed.append((stmt, params))
        if not self._responses:
            return _FakeResult([])
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return _FakeResult(nxt)


# ── cross_section_repo primitives ─────────────────────────────────────────────


async def test_load_sw_l1_by_symbol_walks_tree_to_l1() -> None:
    classes = [
        SimpleNamespace(
            industry_code="801010", industry_name="农林牧渔", level=1, parent_code=None
        ),
        SimpleNamespace(
            industry_code="801011", industry_name="养殖业", level=2, parent_code="801010"
        ),
        SimpleNamespace(
            industry_code="801012", industry_name="生猪养殖", level=3, parent_code="801011"
        ),
        SimpleNamespace(industry_code="ORPHAN", industry_name="孤立", level=3, parent_code="MISS"),
    ]
    members = [("002714", "801012"), ("300498", "801011"), ("600000", "ORPHAN")]
    db = _RecordingSession([classes, members])

    mapping = await cross_section_repo.load_sw_l1_by_symbol(db)  # type: ignore[arg-type]

    assert mapping == {"002714": "农林牧渔", "300498": "农林牧渔"}
    assert len(db.executed) == 2


async def test_load_native_60d_features_converts_types_and_preserves_none() -> None:
    as_of = date(2026, 10, 20)
    rows = [
        SimpleNamespace(
            stock_id=1, avg_amount_yi=2.345, trend_r2=0.712, ma_bullish=1, annual_vol=0.285
        ),
        SimpleNamespace(
            stock_id=2, avg_amount_yi=None, trend_r2=None, ma_bullish=None, annual_vol=None
        ),
    ]
    db = _RecordingSession([rows])

    out = await cross_section_repo.load_native_60d_features(db, as_of)  # type: ignore[arg-type]

    assert out == {
        1: (2.345, 0.712, True, 0.285),
        2: (None, None, None, None),
    }
    stmt_text, params = db.executed[0]
    assert "regr_r2" in str(stmt_text)
    assert "daily_quotes" in str(stmt_text)
    assert params == {"as_of": as_of}


async def test_load_latest_pit_metrics_empty_and_non_empty() -> None:
    as_of = date(2026, 10, 20)
    empty_db = _RecordingSession([])
    assert (
        await cross_section_repo.load_latest_pit_metrics(empty_db, as_of, ())  # type: ignore[arg-type]
        == {}
    )
    assert empty_db.executed == []

    ann_roe = date(2026, 8, 25)
    ann_ocf = date(2026, 8, 26)
    db = _RecordingSession([[(10, "roe", 18.5, ann_roe), (10, "ocf_to_net_profit", 1.12, ann_ocf)]])

    res = await cross_section_repo.load_latest_pit_metrics(
        db,
        as_of,
        ("roe", "ocf_to_net_profit"),
        lookback_days=550,  # type: ignore[arg-type]
    )
    assert res == {(10, "roe"): (18.5, ann_roe), (10, "ocf_to_net_profit"): (1.12, ann_ocf)}
    sql_str = str(db.executed[0][0].compile(dialect=postgresql.dialect()))
    assert "distinct on" in sql_str.lower()
    assert "coalesce" in sql_str.lower()
    assert "financial_metrics" in sql_str


async def test_load_dossier_red_flags_maps_and_tolerates_table_errors() -> None:
    as_of = date(2026, 10, 20)
    db = _RecordingSession(
        [
            [(1, 35.2), (2, None)],
            [(2, "保留意见"), (3, "标准无保留意见"), (4, "无法表示意见")],
        ]
    )
    pledges, non_std = await cross_section_repo.load_dossier_red_flags(db, as_of)  # type: ignore[arg-type]
    assert pledges == {1: 35.2}
    assert non_std == {2, 4}

    err_db = _RecordingSession([RuntimeError("no pledge table"), RuntimeError("no audit table")])
    pledges_err, non_std_err = await cross_section_repo.load_dossier_red_flags(
        err_db,
        as_of,  # type: ignore[arg-type]
    )
    assert pledges_err == {}
    assert non_std_err == set()


async def test_load_upcoming_unlock_ts_codes() -> None:
    as_of = date(2026, 10, 20)
    db_zero = _RecordingSession([])
    assert (
        await cross_section_repo.load_upcoming_unlock_ts_codes(db_zero, as_of, 0)  # type: ignore[arg-type]
        == set()
    )
    assert db_zero.executed == []

    db = _RecordingSession([["600519.SH", "000001.SZ"]])
    codes = await cross_section_repo.load_upcoming_unlock_ts_codes(db, as_of, 30)  # type: ignore[arg-type]
    assert codes == {"600519.SH", "000001.SZ"}
    assert "share_floats" in str(db.executed[0][0].compile(dialect=postgresql.dialect()))


# ── materialize_stock_features_for_date & scheduler tail step ─────────────────


async def test_materialize_stock_features_for_date_upserts_and_guards_outliers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    as_of = date(2026, 10, 20)
    captured: list[dict[str, Any]] = []

    async def _fake_native(_db: Any, _as_of: date) -> dict[int, Any]:
        return {
            1: (3.2, 0.7123456, True, 0.2456789),
            2: (1.0, None, None, None),  # all 3 materialized cols None -> skipped
            3: (0.8, math.nan, False, math.inf),  # non-finite coerced to None, ma_bullish kept
        }

    async def _fake_upsert(_db: Any, model: Any, rows: list[dict[str, Any]], **kw: Any) -> int:
        captured.append({"model": model, "rows": rows, "kw": kw})
        return len(rows)

    monkeypatch.setattr(cross_section_repo, "load_native_60d_features", _fake_native)
    monkeypatch.setattr(feature_service, "pg_upsert", _fake_upsert)

    cnt = await feature_service.materialize_stock_features_for_date(object(), as_of)  # type: ignore[arg-type]
    assert cnt == 2
    assert len(captured) == 1
    call = captured[0]
    assert call["kw"]["constraint"] == "uq_stock_features_key"
    assert tuple(call["kw"]["update_cols"]) == ("trend_r2", "ma_bullish", "annual_volatility")
    assert call["rows"] == [
        {
            "stock_id": 1,
            "asof_date": as_of,
            "window_days": 60,
            "trend_r2": 0.7123,
            "ma_bullish": True,
            "annual_volatility": 0.245679,
        },
        {
            "stock_id": 3,
            "asof_date": as_of,
            "window_days": 60,
            "trend_r2": None,
            "ma_bullish": False,
            "annual_volatility": None,
        },
    ]

    async def _empty_native(_db: Any, _as_of: date) -> dict[int, Any]:
        return {}

    monkeypatch.setattr(cross_section_repo, "load_native_60d_features", _empty_native)
    assert (
        await feature_service.materialize_stock_features_for_date(object(), as_of)  # type: ignore[arg-type]
        == 0
    )


async def test_reconcile_market_data_job_isolates_feature_materialization_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class _FakeSession:
        async def commit(self) -> None:
            events.append("commit")

    class _Ctx:
        async def __aenter__(self) -> _FakeSession:
            return _FakeSession()

        async def __aexit__(self, *exc: Any) -> None:
            return None

    async def _noop(*_a: Any, **_kw: Any) -> None:
        return None

    async def _reconcile(**_kw: Any) -> dict[str, Any]:
        return {"expected_latest": "2026-10-20"}

    async def _fail_materialize(_db: Any, _day: date) -> int:
        events.append("materialize_called")
        raise RuntimeError("transient DB glitch")

    monkeypatch.setattr("app.core.database.async_session_factory", _Ctx)
    monkeypatch.setattr(jobs, "_run_reconcile", _reconcile)
    monkeypatch.setattr(jobs, "_refresh_panorama", _noop)
    monkeypatch.setattr(jobs, "_converge_derived_metrics", _noop)
    monkeypatch.setattr(jobs, "_refresh_limit_up_facts", _noop)
    monkeypatch.setattr(jobs, "_run_data_quality", _noop)
    monkeypatch.setattr(feature_service, "materialize_stock_features_for_date", _fail_materialize)

    # Error-isolated: must NOT raise even if materialize_stock_features_for_date fails
    await jobs.reconcile_market_data_job()
    assert events == ["materialize_called"]


# ── Split strategy_engine backwards-compatible re-exports ─────────────────────


def test_strategy_engine_reexports_and_circular_import_safety() -> None:
    assert strategy_engine.STRATEGY_TEMPLATES is strategy_templates.STRATEGY_TEMPLATES
    assert strategy_engine.TEMPLATE_BY_ID is strategy_templates.TEMPLATE_BY_ID
    assert strategy_engine.TEMPLATE_STYLE_TAGS is strategy_templates.TEMPLATE_STYLE_TAGS
    assert strategy_engine.BACKTEST_COST_NOTE is strategy_templates.BACKTEST_COST_NOTE
    assert strategy_engine.StockSnapshotRow is strategy_templates.StockSnapshotRow
    assert strategy_engine.run_portfolio_backtest is strategy_backtest.run_portfolio_backtest

    # Verify fresh Python interpreters can import modules in ANY order without circular imports
    for first_mod in (
        "app.services.strategy_backtest",
        "app.services.strategy_templates",
        "app.services.strategy_engine",
    ):
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                f"import {first_mod}; "
                "from app.services import strategy_engine as se, "
                "strategy_backtest as sb, strategy_templates as st; "
                "assert se.run_portfolio_backtest is sb.run_portfolio_backtest; "
                "assert se.StockSnapshotRow is st.StockSnapshotRow",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"Import order starting with {first_mod} failed: {proc.stderr}"


async def test_strategy_service_delegates_to_cross_section_repo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    strategy_service.clear_strategy_memory_caches()
    as_of = date(2026, 10, 20)
    called: list[str] = []

    class _SnapDB:
        def __init__(self) -> None:
            self._n = 0

        async def execute(self, _stmt: Any) -> Any:
            self._n += 1
            if self._n == 1:
                return SimpleNamespace(scalar_one_or_none=lambda: as_of)
            return SimpleNamespace(
                all=lambda: [
                    SimpleNamespace(
                        id=7,
                        symbol="600519",
                        name="贵州茅台",
                        exchange="Shanghai_Stocks",
                        list_date=date(2001, 8, 27),
                        db_close=1500.0,
                        pe_ttm=22.0,
                        pb=7.5,
                        dv_ratio=2.1,
                        total_mv=1.9e12,
                        q_close=1510.0,
                        pct_chg=1.2,
                        trend_r2=None,
                        ma_bullish=None,
                        annual_volatility=None,
                        total_return=0.15,
                    )
                ]
            )

    class _FakeCache:
        async def get(self, _k: str) -> Any:
            return None

    async def _native(_db: Any, d: date) -> dict[int, Any]:
        called.append("native_60d")
        assert d == as_of
        return {7: (45.2, 0.72, True, 0.24)}

    async def _pit(_db: Any, d: date, keys: Any, *, lookback_days: int = 550) -> dict[Any, Any]:
        called.append("pit_metrics")
        assert d == as_of
        assert tuple(keys) == ("roe", "ocf_to_net_profit")
        assert lookback_days == 550
        return {
            (7, "roe"): (28.5, date(2026, 8, 25)),
            (7, "ocf_to_net_profit"): (1.15, date(2026, 8, 25)),
        }

    async def _sw(_db: Any) -> dict[str, str]:
        called.append("sw_l1")
        return {"600519": "食品饮料"}

    async def _flags(_db: Any, d: date) -> tuple[dict[int, float], set[int]]:
        called.append("red_flags")
        assert d == as_of
        return ({7: 2.5}, set())

    async def _unlocks(_db: Any, d: date, days: int) -> set[str]:
        called.append("unlocks")
        assert d == as_of and days == 30
        return {"600519.SH"}

    async def _reg(_cache: Any) -> set[str]:
        return set()

    monkeypatch.setattr(cross_section_repo, "load_native_60d_features", _native)
    monkeypatch.setattr(cross_section_repo, "load_latest_pit_metrics", _pit)
    monkeypatch.setattr(cross_section_repo, "load_sw_l1_by_symbol", _sw)
    monkeypatch.setattr(cross_section_repo, "load_dossier_red_flags", _flags)
    monkeypatch.setattr(cross_section_repo, "load_upcoming_unlock_ts_codes", _unlocks)
    monkeypatch.setattr(strategy_service, "_load_regulatory_symbols", _reg)

    bundle = await strategy_service._get_or_load_daily_snapshot(
        _SnapDB(),
        _FakeCache(),
        as_of,
        30,  # type: ignore[arg-type]
    )
    strategy_service.clear_strategy_memory_caches()

    assert called == ["native_60d", "pit_metrics", "sw_l1", "red_flags", "unlocks"]
    assert len(bundle.rows) == 1
    row = bundle.rows[0]
    assert row.sw_l1 == "食品饮料"
    assert row.roe == 28.5
    assert row.ocf_to_net_profit == 1.15
    assert row.avg_amount_yi == 45.2
    assert row.trend_r2 == 0.72
    assert row.ma_bullish is True
    assert row.annual_volatility == 0.24
    assert row.pledge_ratio_pct == 2.5
    assert row.has_upcoming_unlock is True
