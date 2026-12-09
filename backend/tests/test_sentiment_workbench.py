"""Unit tests for sentiment workbench analytics, sector crowding, and stock sentiment."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.services import sentiment_workbench_service as svc


def _days(n: int, start: date = date(2025, 1, 1)) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


def test_spearman_rank_ic_handles_monotonic_ties_and_sample_gate() -> None:
    xs = [float(i) for i in range(40)]
    ys = [float(i * 2 + 1) for i in range(40)]
    assert svc.spearman_rank_ic(xs, ys) == 1.0
    assert svc.spearman_rank_ic(xs, list(reversed(ys))) == -1.0
    # Insufficient sample gate (< 30) returns None instead of noisy correlation
    assert svc.spearman_rank_ic(xs[:15], ys[:15]) is None
    # Constant input has zero variance -> None
    assert svc.spearman_rank_ic([1.0] * 40, ys) is None


def test_compute_clock_trail_skips_nulls_and_computes_deltas() -> None:
    ds = _days(25)
    pts: list[tuple[date, float | None]] = [
        (d, None if i == 10 else float(30 + i * 2)) for i, d in enumerate(ds)
    ]
    d5, d20, trail = svc.compute_clock_trail(pts, trail_len=5)
    assert len(trail) == 5
    # Valid sequence has 24 values; last=78, -6th=68 -> +10; -21st=36 -> +42
    assert d5 == pytest.approx(10.0)
    assert d20 == pytest.approx(42.0)
    assert trail[-1].value == 78.0
    assert trail[-1].momentum_20d == pytest.approx(42.0)


def test_compute_pillar_attribution_and_dispersion() -> None:
    extra = {
        "constituents": {
            "above_ma20_ratio": {
                "participated": True,
                "percentile": 0.90,
                "weight_effective": 0.25,
            },
            "advance_decline_ratio": {
                "participated": True,
                "percentile": 0.80,
                "weight_effective": 0.25,
            },
            "qvix_50etf": {"participated": True, "percentile": 0.20, "weight_effective": 0.25},
            "if_basis": {"participated": True, "percentile": 0.30, "weight_effective": 0.25},
        }
    }
    pillars, dispersion = svc.compute_pillar_attribution(extra, erp_pctile=75.0)
    by_key = {p.key: p for p in pillars}
    assert by_key["breadth_momentum"].score == pytest.approx(85.0)
    assert by_key["volatility_derivatives"].score == pytest.approx(25.0)
    assert by_key["activity_leverage"].score is None
    assert by_key["valuation_anchor"].score == 75.0
    assert dispersion == pytest.approx(30.0)


def test_compute_conditional_backtest_dedupes_and_gates_small_samples() -> None:
    ds = _days(120)
    closes = [100.0 + i * 0.5 for i in range(120)]
    # Consecutive cluster (days 5,6,7) should deduplicate to 1 trigger under 5d cooldown
    triggers = [(ds[i], "10.0分") for i in (5, 6, 7, 20, 35, 50, 65, 80)]
    scen = svc.compute_conditional_backtest(
        triggers,
        ds,
        closes,
        key="cold_p15",
        label="极冷",
        description="test",
        horizons=(5, 20),
        cooldown_days=5,
    )
    h5 = scen.horizons[0]
    assert h5.sample_count == 6
    assert h5.win_rate == 100.0
    assert h5.median_return_pct is not None and h5.median_return_pct > 0
    assert len(h5.bins) == len(svc.HIST_LABELS)

    # Small sample (<5) must withhold win_rate & median_return_pct
    tiny = svc.compute_conditional_backtest(
        [(ds[5], "10分"), (ds[20], "11分")],
        ds,
        closes,
        key="tiny",
        label="tiny",
        description="tiny",
        horizons=(5,),
    )
    assert tiny.horizons[0].sample_count == 2
    assert tiny.horizons[0].win_rate is None
    assert tiny.horizons[0].median_return_pct is None


def test_detect_volume_turn_dates_catches_low_streak_then_expansion() -> None:
    ds = _days(30)
    vols = [1000.0] * 15 + [400.0, 380.0, 390.0, 370.0, 720.0] + [900.0] * 10
    hits = svc.detect_volume_turn_dates(
        list(zip(ds, vols, strict=True)), low_pctile=25.0, min_low_days=3, expand_ratio=1.4
    )
    assert len(hits) == 1
    assert hits[0][0] == ds[19]
    assert "地量" in hits[0][1]


def test_build_sector_and_stock_series_produce_continuous_scores() -> None:
    ds = _days(25)
    mkt_amount = {d: 10000.0 for d in ds}
    sec_rows = [
        {
            "l1_code": "801080",
            "l1_name": "电子",
            "trade_date": d,
            "member_count": 100,
            "total_amount": 800.0 + i * 20.0,
            "advance_ratio": 40.0 + i * 1.5,
            "above_ma20_ratio": 35.0 + i * 2.0,
            "avg_turnover_rate": 1.5 + i * 0.05,
            "pct_chg_avg": 0.5,
            "pe_ttm_median": 32.5,
        }
        for i, d in enumerate(ds)
    ]
    summary, series = svc.build_sector_series_from_rows(sec_rows, mkt_amount)
    assert summary.industry_code == "801080"
    assert summary.score is not None and summary.score > 80.0
    assert len(series) == 25
    assert series[-1].amount_share_pct is not None

    stk_rows = [
        {
            "trade_date": d,
            "close": 20.0 + i * 0.3,
            "pct_chg": 1.2,
            "amount": 5000.0 + i * 100.0,
            "turnover_rate_f": 1.2 + i * 0.1,
            "volume_ratio": 0.9 + i * 0.05,
            "pe_ttm": 25.0,
        }
        for i, d in enumerate(ds)
    ]
    stk_series, turn_pct, pe_pct, ret20, pe_val, _ = svc.build_stock_sentiment_series(stk_rows)
    assert len(stk_series) == 25
    assert stk_series[-1].score is not None
    assert turn_pct == 100.0
    assert pe_val == 25.0
    assert ret20 is not None and ret20 > 0
    assert pe_pct is not None


def test_sliding_window_percentile_matches_bruteforce() -> None:
    vals: list[float | None] = [None if i % 7 == 0 else float((i * 13) % 29) for i in range(60)]
    fast = svc._trailing_pctile_series(vals, window=15, min_samples=5)
    for i, cur in enumerate(vals):
        lo = max(0, i - 14)
        sample = [v for v in vals[lo : i + 1] if v is not None]
        if cur is None or len(sample) < 5:
            assert fast[i] is None
        else:
            expected = round(100.0 * sum(1 for v in sample if v <= cur) / len(sample), 1)
            assert fast[i] == expected


@pytest.mark.asyncio
async def test_single_flight_raw_coalesces_concurrent_misses() -> None:
    import asyncio

    class _FakeCache:
        def __init__(self) -> None:
            self.store: dict[str, str] = {}

        async def get_raw(self, key: str) -> str | None:
            return self.store.get(key)

        async def set_raw(self, key: str, raw: str | bytes, ttl: int | None = None) -> None:
            self.store[key] = raw if isinstance(raw, str) else raw.decode("utf-8")

    cache = _FakeCache()
    calls = 0

    async def _compute() -> str:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.02)
        return '{"ok":true}'

    results = await asyncio.gather(
        *(svc._single_flight_raw(cache, "test:sf:key", _compute) for _ in range(8))
    )
    assert calls == 1
    assert all(r == '{"ok":true}' for r in results)
    # Subsequent call hits raw cache directly
    second = await svc._single_flight_raw(cache, "test:sf:key", _compute)
    assert second == '{"ok":true}'
    assert calls == 1


def test_market_metric_queries_filter_stock_id_zero() -> None:
    """Guard against IndustryMetric.stock_id.is_(None) regression (market scope uses stock_id=0)."""
    import inspect

    src = inspect.getsource(svc)
    assert "stock_id.is_(None)" not in src
    assert "stock_id == 0" in src
