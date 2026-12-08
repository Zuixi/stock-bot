"""涨停次日溢价前瞻统计：分桶边界 + 纯聚合 + 服务装配（缓存读穿）单测。

门禁口径（`TUSHARE_TOKEN= python -m pytest tests/test_premium_stats.py`）：
**无真实 DB、无网络、无 Redis**——仓储全部 monkeypatch 替身，缓存用 JSON 边界的
假客户端（写入必须能 `json.dumps`，于是 date/Decimal 泄漏会被当场测出来）。
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.services import premium_stats_service as svc
from app.services.premium_stats_service import (
    BOARD_BUCKETS,
    CACHE_TTL,
    DEFAULT_DAYS,
    SEAL_BUCKETS,
    bucket_board,
    bucket_seal,
    build_premium_stats,
    get_premium_stats,
)

D1 = date(2026, 11, 4)
D2 = date(2026, 11, 5)

_AGG_KEYS = {
    "n",
    "open_win_rate",
    "avg_open_premium",
    "avg_next_pct",
    "promotion_rate",
    "low_sample",
}
_GRID = [(s, b) for s, _ in SEAL_BUCKETS for b, _ in BOARD_BUCKETS]


def _row(
    *,
    seal_time: str | None = "09:30:00",
    streak: int = 1,
    close_d: Any = Decimal("10"),
    next_open: Any = Decimal("10.5"),
    next_close: Any = Decimal("11"),
    next_is_lu: bool | None = True,
    symbol: str = "600001",
) -> dict[str, Any]:
    """一条已含次日行情的涨停事实行（价格默认 Decimal，模拟仓储返回）。"""
    return {
        "trade_date": D1,
        "symbol": symbol,
        "streak": streak,
        "seal_time": seal_time,
        "next_date": D2,
        "close_d": close_d,
        "next_open": next_open,
        "next_close": next_close,
        "next_is_lu": next_is_lu,
    }


# 4 条样本，各落一个不同的格；数值手算如下（Decimal 价格 → float 指标）：
# A early/b1: (10.5-10)/10 = +0.05, (11-10)/10 = +0.1, 晋级
# B early/b2: -0.05, -0.02, 未晋级
# C morning/b3: 0.0（不算 win）, +0.05, 晋级
# D late/b4: +0.2, +0.1, 未晋级
_FIXTURE = [
    _row(seal_time="09:30:00", streak=1),
    _row(
        seal_time="10:00:00",
        streak=2,
        next_open=Decimal("9.5"),
        next_close=Decimal("9.8"),
        next_is_lu=False,
    ),
    _row(
        seal_time="11:30:00",
        streak=3,
        close_d=Decimal("20"),
        next_open=Decimal("20"),
        next_close=Decimal("21"),
    ),
    _row(
        seal_time="14:00:01",
        streak=4,
        close_d=Decimal("5"),
        next_open=Decimal("6"),
        next_close=Decimal("5.5"),
        next_is_lu=False,
    ),
]


def _cell(payload: dict[str, Any], seal: str, board: str) -> dict[str, Any]:
    return next(
        c for c in payload["cells"] if c["seal_bucket"] == seal and c["board_bucket"] == board
    )


# ── 分桶边界 ──────────────────────────────────────────────────────────────────


def test_bucket_seal_boundaries() -> None:
    """`HH:MM:SS` 字符串比较：边界值归**前一档**，空值 → unknown。"""
    assert bucket_seal(None) == "unknown"
    assert bucket_seal("") == "unknown"
    assert bucket_seal("09:30:00") == "early"
    assert bucket_seal("10:00:00") == "early"
    assert bucket_seal("10:00:01") == "morning"
    assert bucket_seal("11:30:00") == "morning"
    assert bucket_seal("11:30:01") == "afternoon"
    assert bucket_seal("14:00:00") == "afternoon"
    assert bucket_seal("14:00:01") == "late"
    assert bucket_seal("15:00:00") == "late"


def test_bucket_board_boundaries() -> None:
    assert bucket_board(0) == "b1"
    assert bucket_board(1) == "b1"
    assert bucket_board(2) == "b2"
    assert bucket_board(3) == "b3"
    assert bucket_board(4) == "b4"
    assert bucket_board(7) == "b4"


# ── 纯聚合 ────────────────────────────────────────────────────────────────────


def test_build_premium_stats_exact_metrics_and_full_grid() -> None:
    payload = build_premium_stats(_FIXTURE)

    # 完整 5x4 网格，顺序固定 SEAL_BUCKETS × BOARD_BUCKETS（零样本格也在）。
    assert [(c["seal_bucket"], c["board_bucket"]) for c in payload["cells"]] == _GRID
    assert len(payload["cells"]) == 20
    assert payload["seal_buckets"] == [{"key": k, "label": v} for k, v in SEAL_BUCKETS]
    assert payload["board_buckets"] == [{"key": k, "label": v} for k, v in BOARD_BUCKETS]

    overall = payload["overall"]
    assert set(overall) == _AGG_KEYS
    assert payload["samples"] == 4
    assert overall == {
        "n": 4,
        "open_win_rate": 0.5,  # A、D 为正溢价；C 恰好 0，不算 win
        "avg_open_premium": 0.05,
        "avg_next_pct": 0.0575,
        "promotion_rate": 0.5,
        "low_sample": True,
    }

    assert _cell(payload, "early", "b1") == {
        "seal_bucket": "early",
        "board_bucket": "b1",
        "n": 1,
        "open_win_rate": 1.0,
        "avg_open_premium": 0.05,
        "avg_next_pct": 0.1,
        "promotion_rate": 1.0,
        "low_sample": True,
    }
    assert _cell(payload, "early", "b2") == {
        "seal_bucket": "early",
        "board_bucket": "b2",
        "n": 1,
        "open_win_rate": 0.0,
        "avg_open_premium": -0.05,
        "avg_next_pct": -0.02,
        "promotion_rate": 0.0,
        "low_sample": True,
    }
    assert _cell(payload, "morning", "b3") == {
        "seal_bucket": "morning",
        "board_bucket": "b3",
        "n": 1,
        "open_win_rate": 0.0,  # 0.0 溢价不是 win
        "avg_open_premium": 0.0,
        "avg_next_pct": 0.05,
        "promotion_rate": 1.0,
        "low_sample": True,
    }
    assert _cell(payload, "late", "b4") == {
        "seal_bucket": "late",
        "board_bucket": "b4",
        "n": 1,
        "open_win_rate": 1.0,
        "avg_open_premium": 0.2,
        "avg_next_pct": 0.1,
        "promotion_rate": 0.0,
        "low_sample": True,
    }

    # 零样本格：指标 None、low_sample=True。
    zero = _cell(payload, "early", "b3")
    assert zero["n"] == 0
    assert zero["open_win_rate"] is None
    assert zero["avg_open_premium"] is None
    assert zero["avg_next_pct"] is None
    assert zero["promotion_rate"] is None
    assert zero["low_sample"] is True


def test_build_premium_stats_skips_rows_with_missing_prices() -> None:
    """任一价格缺失或当日收盘为 0 → 跳过（缺失 ≠ 0），不进 n、不进均值。"""
    rows = [
        *_FIXTURE,
        _row(close_d=None),
        _row(next_open=None),
        _row(next_close=None),
        _row(close_d=0),
        _row(close_d=Decimal("0")),
    ]
    payload = build_premium_stats(rows)
    assert payload["samples"] == 4
    assert payload["overall"]["n"] == 4
    assert payload["overall"]["avg_open_premium"] == 0.05
    # 被跳过的行没有制造额外格样本。
    assert sum(c["n"] for c in payload["cells"]) == 4


def test_build_premium_stats_empty_is_all_none() -> None:
    payload = build_premium_stats([])
    assert payload["samples"] == 0
    assert payload["overall"] == {
        "n": 0,
        "open_win_rate": None,
        "avg_open_premium": None,
        "avg_next_pct": None,
        "promotion_rate": None,
        "low_sample": True,
    }
    assert len(payload["cells"]) == 20
    assert all(c["n"] == 0 and c["low_sample"] is True for c in payload["cells"])
    assert all(c["avg_open_premium"] is None for c in payload["cells"])


def test_low_sample_threshold_at_20() -> None:
    """`n < 20` → True；恰好 20 → False；`n == 0` 即便阈值 0 也保持 True。"""
    twenty = [_row(symbol=f"60{i:04d}") for i in range(20)]
    full = build_premium_stats(twenty)
    assert full["overall"]["n"] == 20
    assert full["overall"]["low_sample"] is False
    assert _cell(full, "early", "b1")["n"] == 20
    assert _cell(full, "early", "b1")["low_sample"] is False

    nineteen = build_premium_stats(twenty[:19])
    assert nineteen["overall"]["n"] == 19
    assert nineteen["overall"]["low_sample"] is True
    assert _cell(nineteen, "early", "b1")["low_sample"] is True

    # 阈值可调 + n == 0 永远是小样本。
    custom = build_premium_stats(twenty, low_sample_n=25)
    assert custom["overall"]["low_sample"] is True
    assert build_premium_stats([], low_sample_n=0)["overall"]["low_sample"] is True


# ── 服务装配（monkeypatch 仓储 + 假缓存）───────────────────────────────────────


class _FakeRepo:
    def __init__(
        self,
        *,
        as_of: date | None,
        dates: list[date],
        outcomes: list[dict[str, Any]],
        missing_dates: list[date] | None = None,
    ) -> None:
        self.as_of = as_of
        self.dates = dates
        self.outcomes = outcomes
        self.missing_dates = missing_dates or []
        self.calls = {"latest": 0, "dates": 0, "outcomes": 0, "missing": 0}
        self.date_limits: list[int] = []
        self.outcome_dates: list[date] | None = None

    async def latest_limit_up_stock_date(self, db: Any) -> date | None:
        self.calls["latest"] += 1
        return self.as_of

    async def list_recent_trade_dates(self, db: Any, as_of: date, limit: int) -> list[date]:
        self.calls["dates"] += 1
        self.date_limits.append(limit)
        return self.dates

    async def limit_up_stock_daily_missing_dates(self, db: Any, dates: list[date]) -> list[date]:
        self.calls["missing"] += 1
        return [d for d in self.missing_dates if d in dates]

    async def list_limit_up_fact_outcomes(self, db: Any, dates: list[date]) -> list[dict[str, Any]]:
        self.calls["outcomes"] += 1
        self.outcome_dates = dates
        return self.outcomes


class _FakeCache:
    """Redis 的 JSON 边界替身：`json.dumps` 不带 `default=`，写 date/Decimal 会当场炸。"""

    def __init__(self, payload: Any = None) -> None:
        self._raw = None if payload is None else json.dumps(payload, ensure_ascii=False)
        self.gets: list[str] = []
        self.sets: list[tuple[str, Any, int | None]] = []

    async def get(self, key: str) -> Any | None:
        self.gets.append(key)
        return None if self._raw is None else json.loads(self._raw)

    async def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        self._raw = json.dumps(value, ensure_ascii=False)  # raises on non JSON-safe values
        self.sets.append((key, value, ttl))


def _install_repo(monkeypatch: pytest.MonkeyPatch, fake: _FakeRepo) -> None:
    for name in (
        "latest_limit_up_stock_date",
        "list_recent_trade_dates",
        "limit_up_stock_daily_missing_dates",
        "list_limit_up_fact_outcomes",
    ):
        monkeypatch.setattr(svc.limit_up_repo, name, getattr(fake, name))


async def test_get_premium_stats_payload_shape_and_cache_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeRepo(as_of=D2, dates=[D1, D2], outcomes=_FIXTURE)
    _install_repo(monkeypatch, fake)
    cache = _FakeCache()

    payload = await get_premium_stats(None, cache)

    assert payload["as_of"] == D2.isoformat()
    # 窗口自描述报**被采样的**天数：服务多取一天只为给最后一天提供"次日"，
    # samples 必须 == days 而不是 days+1（否则前端读成"实际 > 请求"）。
    assert payload["window"] == {
        "days": DEFAULT_DAYS,
        "start": D1.isoformat(),
        "end": D1.isoformat(),
        "samples": 1,
    }
    assert payload["samples"] == 4
    assert payload["overall"]["n"] == 4
    assert payload["degraded_reason"] is None
    assert len(payload["cells"]) == 20

    # +1 天：窗口最后一天也要有次日可观测。
    assert fake.date_limits == [DEFAULT_DAYS + 1]
    assert fake.outcome_dates == [D1, D2]

    expected_key = f"market:limit-up:premium:v2:{DEFAULT_DAYS}:{D2.isoformat()}"
    assert cache.sets == [(expected_key, payload, CACHE_TTL)]
    assert cache.gets == [expected_key]


async def test_get_premium_stats_no_fact_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRepo(as_of=None, dates=[D1, D2], outcomes=_FIXTURE)
    _install_repo(monkeypatch, fake)
    cache = _FakeCache()

    payload = await get_premium_stats(None, cache, days=60)

    assert payload["as_of"] is None
    assert payload["window"] == {"days": 60, "start": None, "end": None, "samples": 0}
    assert payload["samples"] == 0
    assert payload["degraded_reason"] == "no_fact_rows"
    assert payload["overall"]["n"] == 0
    assert payload["overall"]["avg_open_premium"] is None
    assert payload["overall"]["low_sample"] is True
    assert len(payload["cells"]) == 20
    assert all(c["n"] == 0 for c in payload["cells"])
    # 没有 as_of 就没有缓存键 → 不读也不写，也不查窗口。
    assert cache.gets == [] and cache.sets == []
    assert fake.calls == {"latest": 1, "dates": 0, "outcomes": 0, "missing": 0}


async def test_get_premium_stats_cache_hit_skips_repo(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRepo(as_of=D2, dates=[D1, D2], outcomes=_FIXTURE)
    _install_repo(monkeypatch, fake)
    cache = _FakeCache()

    first = await get_premium_stats(None, cache, days=60)
    calls_after_first = dict(fake.calls)
    second = await get_premium_stats(None, cache, days=60)

    # 第二次是缓存命中：`as_of` 仍要查（键的一部分），窗口与事实查询都不再跑。
    assert second == first
    assert fake.calls["latest"] == calls_after_first["latest"] + 1
    assert fake.calls["dates"] == calls_after_first["dates"] == 1
    assert fake.calls["outcomes"] == calls_after_first["outcomes"] == 1
    assert len(cache.sets) == 1  # 命中不再回写

    # 不同 days 是不同的键，不能串味。
    assert cache.gets[0] == f"market:limit-up:premium:v2:60:{D2.isoformat()}"
    assert cache.gets[1] == cache.gets[0]


@pytest.mark.parametrize("days", [0, 29, 251, 1000])
async def test_get_premium_stats_days_out_of_range(
    monkeypatch: pytest.MonkeyPatch, days: int
) -> None:
    fake = _FakeRepo(as_of=D2, dates=[], outcomes=[])
    _install_repo(monkeypatch, fake)

    with pytest.raises(ValueError):
        await get_premium_stats(None, None, days=days)
    assert fake.calls == {"latest": 0, "dates": 0, "outcomes": 0, "missing": 0}


@pytest.mark.parametrize("days", [svc.MIN_DAYS, svc.MAX_DAYS])
async def test_get_premium_stats_days_boundaries_accepted(
    monkeypatch: pytest.MonkeyPatch, days: int
) -> None:
    fake = _FakeRepo(as_of=D2, dates=[D1, D2], outcomes=_FIXTURE)
    _install_repo(monkeypatch, fake)

    payload = await get_premium_stats(None, None, days=days)
    assert payload["window"]["days"] == days
    assert payload["degraded_reason"] is None


async def test_get_premium_stats_no_samples(monkeypatch: pytest.MonkeyPatch) -> None:
    """窗口有交易日但没有任何可计算样本 → `no_samples`（不是 `no_fact_rows`）。"""
    fake = _FakeRepo(as_of=D2, dates=[D1], outcomes=[])
    _install_repo(monkeypatch, fake)
    cache = _FakeCache()

    payload = await get_premium_stats(None, cache, days=30)

    assert payload["window"]["samples"] == 1
    assert payload["samples"] == 0
    assert payload["degraded_reason"] == "no_samples"
    assert payload["overall"]["n"] == 0
    assert len(payload["cells"]) == 20


async def test_get_premium_stats_without_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """`cache=None`（测试 / 无 Redis 环境）时跳过缓存，直接算。"""
    fake = _FakeRepo(as_of=D2, dates=[D1, D2], outcomes=_FIXTURE)
    _install_repo(monkeypatch, fake)

    payload = await get_premium_stats(None, None, days=30)
    assert payload["samples"] == 4
    assert payload["as_of"] == D2.isoformat()


# ── 缺次日事实：不可观测 ≠ 未晋级（2026-12 review）─────────────────────────


def test_promotion_rate_ignores_unobservable_next_days() -> None:
    """`next_is_lu=None` 只从晋级率分母剔除；溢价/涨幅仍计入。"""
    outcomes = [
        _row(seal_time="09:30:00", streak=1, next_is_lu=True),
        _row(seal_time="09:30:00", streak=1, next_is_lu=False),
        _row(seal_time="09:30:00", streak=1, next_is_lu=None),
    ]

    payload = build_premium_stats(outcomes)

    assert payload["overall"]["n"] == 3
    assert payload["overall"]["promotion_rate"] == pytest.approx(0.5)
    assert payload["overall"]["avg_open_premium"] == pytest.approx(0.05)


async def test_get_premium_stats_marks_facts_gap_and_drops_unobservable_promotion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """次日整日缺事实 ⇒ `facts_gap`，且不能把"无行"当"没涨停"算进晋级率。"""
    fake = _FakeRepo(as_of=D2, dates=[D1, D2], outcomes=_FIXTURE, missing_dates=[D2])
    _install_repo(monkeypatch, fake)

    payload = await get_premium_stats(None, None, days=30)

    assert payload["degraded_reason"] == "facts_gap"
    assert payload["overall"]["n"] == 4
    assert payload["overall"]["promotion_rate"] is None
    # 溢价/涨幅仍按可观测价格算，不受缺事实日影响。
    assert payload["overall"]["avg_open_premium"] is not None


async def test_get_premium_stats_sql_null_on_present_day_means_not_promoted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """次日**已入库**时 LEFT JOIN 的 NULL = 该股次日没涨停（False），不是不可观测。

    回归：若把这种 NULL 也当 None，晋级率分母只剩"次日又涨停"的样本 → 恒 100%。
    """
    outcomes = [
        _row(next_is_lu=None, symbol="600001"),
        _row(next_is_lu=True, symbol="600002"),
    ]
    fake = _FakeRepo(as_of=D2, dates=[D1, D2], outcomes=outcomes, missing_dates=[])
    _install_repo(monkeypatch, fake)

    payload = await get_premium_stats(None, None, days=30)

    assert payload["degraded_reason"] is None
    assert payload["overall"]["promotion_rate"] == pytest.approx(0.5)
