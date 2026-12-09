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

    from app.repositories import industry_metric_repo as im_repo
    from app.repositories import sentiment_workbench_repo as sw_repo
    from app.services import sentiment_quant_engine as quant

    for mod in (svc, im_repo, sw_repo):
        src = inspect.getsource(mod)
        assert "stock_id.is_(None)" not in src

    repo_src = inspect.getsource(im_repo)
    assert 'IM.industry_key == "market"' in repo_src or "IM.industry_key == 'market'" in repo_src
    assert "IM.stock_id == 0" in repo_src

    quant_src = inspect.getsource(quant)
    for forbidden in ("sqlalchemy", "redis", "app.repositories", "app.models"):
        assert forbidden not in quant_src


def test_quant_engine_edge_cases_and_regime_classification() -> None:
    from app.services import sentiment_quant_engine as quant

    assert quant.classify_sector_regime(None) == "样本不足"
    assert quant.classify_sector_regime(90.0) == "极端过热"
    assert quant.classify_sector_regime(72.0) == "偏热活跃"
    assert quant.classify_sector_regime(50.0) == "中性温和"
    assert quant.classify_sector_regime(20.0) == "偏冷收缩"
    assert quant.classify_sector_regime(10.0) == "冰点冷门"
    assert quant.triple_alignment_summary(50.0, 50.0, None, "电子") == (
        "个股历史样本不足，暂无法生成三层共振摘要。"
    )
    assert "显著强于板块" in quant.triple_alignment_summary(60.0, 40.0, 65.0, "电子")
    assert "明显滞后于板块" in quant.triple_alignment_summary(60.0, 70.0, 45.0, "电子")


@pytest.mark.asyncio
async def test_industry_metric_repo_market_ssot_queries() -> None:
    from app.repositories import industry_metric_repo as im_repo

    executed: list[str] = []

    class _FakeResult:
        def all(self) -> list[object]:
            return []

        def scalar_one_or_none(self) -> object | None:
            return None

    class _FakeDB:
        async def execute(self, stmt: object) -> _FakeResult:
            executed.append(str(stmt))
            return _FakeResult()

    db = _FakeDB()
    assert await im_repo.fetch_market_metric_series(db, [], start_date=date(2025, 1, 1)) == []
    await im_repo.fetch_market_metric_series(
        db, ["market_sentiment_composite"], start_date=date(2025, 1, 1)
    )
    await im_repo.fetch_latest_market_metric_value(db, "market_sentiment_composite")
    assert len(executed) == 2
    for sql in executed:
        assert "industry_metrics.industry_key" in sql
        assert "industry_metrics.stock_id" in sql


@pytest.mark.asyncio
async def test_redis_distributed_lock_acquire_release_and_fallback() -> None:
    import redis as sync_redis

    from app.core.redis import CacheClient

    class _FakeRedis:
        def __init__(self, *, fail: bool = False) -> None:
            self.data: dict[str, str] = {}
            self.fail = fail

        async def set(
            self, key: str, value: str, *, nx: bool = False, ex: int | None = None
        ) -> bool:
            if self.fail:
                raise sync_redis.exceptions.ConnectionError("down")
            if nx and key in self.data:
                return False
            self.data[key] = value
            return True

        async def eval(self, _script: str, _numkeys: int, key: str, token: str) -> int:
            if self.fail:
                raise sync_redis.exceptions.ConnectionError("down")
            if self.data.get(key) == token:
                del self.data[key]
                return 1
            return 0

    client = CacheClient(_FakeRedis())  # type: ignore[arg-type]
    tok1 = await client.acquire_lock("k:lock", ttl=15)
    assert tok1 is not None
    # Contention fails to acquire
    assert await client.acquire_lock("k:lock", ttl=15) is None
    # Wrong token does not release
    await client.release_lock("k:lock", "wrong-token")
    assert await client.acquire_lock("k:lock", ttl=15) is None
    # Matching token releases cleanly
    await client.release_lock("k:lock", tok1)
    tok2 = await client.acquire_lock("k:lock", ttl=15)
    assert tok2 is not None and tok2 != tok1

    # Redis-down fallback never raises
    down_client = CacheClient(_FakeRedis(fail=True))  # type: ignore[arg-type]
    assert await down_client.acquire_lock("k:lock") is None
    await down_client.release_lock("k:lock", "any")


def test_api_etag_304_observability_gzip_and_health(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from app.api.deps import get_cache, get_db
    from app.config import settings
    from app.main import app

    payload = '{"items":[{"k":' + '"v"' + ',"pad":"' + ("x" * 1600) + '"}]}'

    async def _fake_sectors_meta(
        _db: object, _cache: object, *, days: int = 120
    ) -> tuple[str, bool, float]:
        return payload, False, 12.34

    monkeypatch.setattr(svc, "get_sector_sentiments_raw_with_meta", _fake_sectors_meta)
    monkeypatch.setattr(settings, "auth_enabled", False)
    monkeypatch.setattr(settings, "app_branch", "Zee/sent-backend-arch")
    monkeypatch.setattr(settings, "app_commit", "abc1234")

    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_cache] = lambda: None
    try:
        with TestClient(app) as client:
            health = client.get("/health")
            assert health.status_code == 200
            hbody = health.json()
            assert hbody["branch"] == "Zee/sent-backend-arch"
            assert hbody["commit"] == "abc1234"

            r1 = client.get("/api/v1/market/sentiment/sectors", headers={"Accept-Encoding": "gzip"})
            assert r1.status_code == 200
            assert r1.headers["x-cache"] == "MISS"
            assert r1.headers["server-timing"].startswith("total;dur=")
            assert "max-age=60" in r1.headers["cache-control"]
            assert r1.headers["etag"].startswith('W/"')
            assert r1.headers.get("content-encoding") == "gzip"

            async def _fake_sectors_hit(
                _db: object, _cache: object, *, days: int = 120
            ) -> tuple[str, bool, float]:
                return payload, True, 0.45

            monkeypatch.setattr(svc, "get_sector_sentiments_raw_with_meta", _fake_sectors_hit)
            r2 = client.get(
                "/api/v1/market/sentiment/sectors",
                headers={"If-None-Match": r1.headers["etag"]},
            )
            assert r2.status_code == 304
            assert r2.content == b""
            assert r2.headers["x-cache"] == "HIT"
            assert r2.headers["etag"] == r1.headers["etag"]
    finally:
        app.dependency_overrides.clear()
