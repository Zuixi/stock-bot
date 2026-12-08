"""涨停生命周期读面：服务装配 + 路由契约（**离线**，无 DB / 无 Redis / 无网络）。

打桩口径：

- `lifecycle_read_service.limit_up_repo` / `premium_stats_service.limit_up_repo` 换成
  异步假仓库，三类读（最近交易日 / 窗口交易日 / 事实行）都由内存列表回答；
- 路由函数**直接 await**（不经 ASGI），这样能逐字断言 pydantic 模型与 501/400/422，
  同时避免真 DB 依赖注入。

覆盖点对齐任务验收：空表 `no_fact_rows` + 5 个零桶、缺口 `facts_gap`（且缺口不劈
episode）、`stage` / `min_boards` 过滤、四种排序、`limit` 截断（`total` 先于截断）、
参数校验 422、异动 6 组计数 + `date_not_found`、以及三个端点的序列化与未开放分支。
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
from fastapi import HTTPException

from app.api.v1 import lifecycle as lifecycle_api
from app.schemas.lifecycle import LifecycleOut, MoversOut, PremiumStatsOut
from app.services import intraday_lifecycle
from app.services import lifecycle_read_service as svc
from app.services import premium_stats_service as premium_svc

BASE_DAY = date(2026, 3, 2)


def _days(n: int) -> list[date]:
    """从 `BASE_DAY` 起 n 个工作日（跳过周末；用于构造确定的有序交易日列表）。"""
    out: list[date] = []
    d = BASE_DAY
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _fact(
    day: date,
    symbol: str,
    *,
    name: str | None = None,
    is_lu: bool = True,
    is_zb: bool = False,
    prev_is_lu: bool = False,
    streak: int = 1,
    seal_time: str | None = "09:35:00",
    seal_fund: float | None = 200_000_000.0,
    break_count: int | None = 0,
    circ_mv: float | None = 1_000_000.0,
) -> dict[str, Any]:
    """一条事实行（形状与 `limit_up_repo.list_limit_up_stock_facts_in_range` 一致）。"""
    return {
        "trade_date": day,
        "symbol": symbol,
        "name": name or symbol,
        "is_lu": is_lu,
        "is_zb": is_zb,
        "prev_is_lu": prev_is_lu,
        "streak": streak,
        "seal_time": seal_time,
        "seal_fund": seal_fund,
        "break_count": break_count,
        "circ_mv": circ_mv,
    }


def _outcome(day: date, symbol: str = "000001", *, streak: int = 1) -> dict[str, Any]:
    """溢价统计样本行（由 `list_limit_up_fact_outcomes` 提供）。"""
    return {
        "trade_date": day,
        "symbol": symbol,
        "streak": streak,
        "seal_time": "09:35:00",
        "next_date": day + timedelta(days=1),
        "close_d": 10.0,
        "next_open": 11.0,
        "next_close": 10.5,
        "next_is_lu": True,
    }


class FakeRepo:
    """内存版 `limit_up_repo`（只实现本任务用到的读函数）。"""

    def __init__(
        self,
        *,
        latest: date | None = None,
        trade_dates: list[date] | None = None,
        facts: list[dict[str, Any]] | None = None,
        outcomes: list[dict[str, Any]] | None = None,
    ) -> None:
        self.latest = latest
        self.trade_dates = list(trade_dates or [])
        self.facts = list(facts or [])
        self.outcomes = list(outcomes or [])
        self.recent_calls: list[tuple[date, int]] = []

    async def latest_limit_up_stock_date(self, db: Any) -> date | None:
        return self.latest

    async def list_recent_trade_dates(self, db: Any, as_of: date, limit: int) -> list[date]:
        self.recent_calls.append((as_of, limit))
        return [d for d in self.trade_dates if d <= as_of][-limit:]

    async def list_limit_up_stock_facts_in_range(
        self, db: Any, start: date, end: date
    ) -> list[dict[str, Any]]:
        return [f for f in self.facts if start <= f["trade_date"] <= end]

    async def list_limit_up_fact_outcomes(self, db: Any, dates: list[date]) -> list[dict[str, Any]]:
        wanted = set(dates)
        return [o for o in self.outcomes if o["trade_date"] in wanted]

    async def limit_up_stock_daily_missing_dates(self, db: Any, dates: list[date]) -> list[date]:
        """本 fixture 的事实窗口视为完整；缺日场景由 `test_premium_stats.py` 覆盖。"""
        return []


@pytest.fixture
def patch_repo(monkeypatch: pytest.MonkeyPatch):
    """把服务层引用的 `limit_up_repo` 换成假仓库（生命周期 + 溢价统计一起）。"""

    def _patch(repo: FakeRepo) -> FakeRepo:
        monkeypatch.setattr(svc, "limit_up_repo", repo)
        monkeypatch.setattr(premium_svc, "limit_up_repo", repo)
        return repo

    return _patch


async def _lifecycle(repo: FakeRepo, **kwargs: Any) -> dict[str, Any]:
    return await svc.get_lifecycle(object(), **kwargs)  # type: ignore[arg-type]


async def _movers(repo: FakeRepo, **kwargs: Any) -> dict[str, Any]:
    return await svc.get_movers(object(), **kwargs)  # type: ignore[arg-type]


# ── 生命周期：空表 / 缺口 / 过滤 ──────────────────────────────────────────────


async def test_empty_table_returns_no_fact_rows_with_five_zero_buckets(patch_repo) -> None:
    patch_repo(FakeRepo(latest=None))

    payload = await _lifecycle(FakeRepo(latest=None))

    assert payload["as_of"] is None
    assert payload["direction"] == "up"
    assert payload["degraded_reason"] == "no_fact_rows"
    assert payload["total"] == 0
    assert payload["episodes"] == []
    assert payload["window"] == {"days": 45, "start": None, "end": None, "samples": 0}
    assert [b["key"] for b in payload["buckets"]] == [
        "0-3d",
        "4-7d",
        "8-15d",
        "16-30d",
        "31d+",
    ]
    assert all(b["count"] == 0 for b in payload["buckets"])


async def test_missing_fact_day_reports_facts_gap_without_splitting_episode(patch_repo) -> None:
    days = _days(5)
    # AAA 在 d0/d2 有事实，d1 整张表没有事实 → 缺口；按"有事实的日期"折叠应是**一段**。
    repo = FakeRepo(
        latest=days[-1],
        trade_dates=days,
        facts=[
            _fact(days[0], "AAA"),
            _fact(days[2], "AAA", streak=2),
            _fact(days[4], "BBB"),
        ],
    )
    patch_repo(repo)

    payload = await _lifecycle(repo)

    assert payload["degraded_reason"] == "facts_gap"
    assert payload["window"] == {
        "days": 45,
        "start": days[0],
        "end": days[4],
        "samples": 3,  # 只有 3 天有事实
    }
    aaa = [e for e in payload["episodes"] if e["symbol"] == "AAA"]
    assert len(aaa) == 1, "数据缺口不得把同一轮 episode 劈成两段"
    assert aaa[0]["days"] == 2
    assert aaa[0]["start_date"] == days[0].isoformat()
    assert aaa[0]["end_date"] == days[2].isoformat()
    assert payload["total"] == 2  # AAA + BBB


async def test_stage_filter_keeps_only_requested_stage(patch_repo) -> None:
    days = _days(2)
    last = days[-1]
    repo = FakeRepo(
        latest=last,
        trade_dates=days,
        facts=[
            # 每个 stage 都必须先有涨停日：episode.boards >= 1 才过默认 min_boards。
            _fact(last, "S_FIRST", streak=1),
            _fact(days[0], "S_BOARD", streak=1),
            _fact(last, "S_BOARD", streak=2),
            _fact(days[0], "S_BROKEN"),
            _fact(last, "S_BROKEN", is_lu=False, is_zb=True),
            _fact(days[0], "S_DROPPED"),
            _fact(last, "S_DROPPED", is_lu=False, prev_is_lu=True),
            _fact(days[0], "S_SILENT"),
            _fact(last, "S_SILENT", is_lu=False),
        ],
    )
    patch_repo(repo)

    all_payload = await _lifecycle(repo, stage="all")
    assert {e["stage"] for e in all_payload["episodes"]} == {
        "first",
        "board",
        "broken",
        "dropped",
        "silent",
    }

    for stage in ("first", "board", "broken", "dropped"):
        payload = await _lifecycle(repo, stage=stage)
        assert payload["total"] == 1
        assert [e["symbol"] for e in payload["episodes"]] == [
            {
                "first": "S_FIRST",
                "board": "S_BOARD",
                "broken": "S_BROKEN",
                "dropped": "S_DROPPED",
            }[stage]
        ]


async def test_min_boards_filters_by_lu_day_count_and_recounts_buckets(patch_repo) -> None:
    days = _days(3)
    repo = FakeRepo(
        latest=days[-1],
        trade_dates=days,
        facts=[
            _fact(days[0], "MULTI", streak=1),
            _fact(days[1], "MULTI", streak=2),
            _fact(days[2], "MULTI", streak=3),
            _fact(days[2], "ONE", streak=1),
        ],
    )
    patch_repo(repo)

    loose = await _lifecycle(repo, min_boards=1)
    assert loose["total"] == 2

    strict = await _lifecycle(repo, min_boards=3)
    assert strict["total"] == 1
    assert [e["symbol"] for e in strict["episodes"]] == ["MULTI"]
    assert strict["episodes"][0]["boards"] == 3
    assert strict["episodes"][0]["max_streak"] == 3
    # 桶按**过滤后**的 episodes 重算（UI 的柱状图与列表必须一致）。
    assert sum(b["count"] for b in strict["buckets"]) == 1


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        ("hot", ["S_HOT", "S_FIRST", "S_BROKEN", "S_DROPPED"]),
        ("space", ["S_HOT", "S_FIRST", "S_BROKEN", "S_DROPPED"]),
        ("fade", ["S_DROPPED", "S_HOT", "S_BROKEN", "S_FIRST"]),
        ("new", ["S_FIRST", "S_HOT", "S_BROKEN", "S_DROPPED"]),
    ],
)
async def test_sort_presets(patch_repo, sort: str, expected: list[str]) -> None:
    days = _days(3)
    repo = FakeRepo(
        latest=days[-1],
        trade_dates=days,
        facts=[
            _fact(days[0], "S_DROPPED"),
            _fact(days[1], "S_DROPPED", is_lu=False, prev_is_lu=True),
            _fact(days[1], "S_BROKEN"),
            _fact(days[2], "S_BROKEN", is_lu=False, is_zb=True),
            _fact(days[2], "S_HOT", streak=5),
            _fact(days[2], "S_FIRST", streak=1),
        ],
    )
    patch_repo(repo)

    payload = await _lifecycle(repo, sort=sort)

    assert [e["symbol"] for e in payload["episodes"]] == expected


async def test_limit_truncates_episodes_but_total_counts_before_limit(patch_repo) -> None:
    days = _days(2)
    repo = FakeRepo(
        latest=days[-1],
        trade_dates=days,
        facts=[
            _fact(days[-1], "AAA"),
            _fact(days[-1], "BBB"),
            _fact(days[-1], "CCC"),
        ],
    )
    patch_repo(repo)

    payload = await _lifecycle(repo, limit=2)

    assert payload["total"] == 3
    assert len(payload["episodes"]) == 2


@pytest.mark.parametrize("days", [0, 1, 20, 44, 91, 120])
async def test_invalid_days_raise_value_error(patch_repo, days: int) -> None:
    patch_repo(FakeRepo(latest=_days(1)[-1]))

    with pytest.raises(ValueError, match="days must be one of"):
        await _lifecycle(FakeRepo(latest=_days(1)[-1]), days=days)


@pytest.mark.parametrize("days", [15, 30, 45, 60, 90])
async def test_allowed_days_are_accepted(patch_repo, days: int) -> None:
    last = _days(1)[-1]
    repo = FakeRepo(latest=last, trade_dates=[last], facts=[_fact(last, "AAA")])
    patch_repo(repo)

    payload = await _lifecycle(repo, days=days)

    assert payload["window"]["days"] == days
    assert payload["degraded_reason"] is None


async def test_invalid_sort_raises_value_error(patch_repo) -> None:
    last = _days(1)[-1]
    repo = FakeRepo(latest=last, trade_dates=[last], facts=[_fact(last, "AAA")])

    with pytest.raises(ValueError, match="sort must be one of"):
        await _lifecycle(repo, sort="momentum")


async def test_no_trade_dates_but_latest_date_still_no_fact_rows(patch_repo) -> None:
    repo = FakeRepo(latest=_days(1)[-1], trade_dates=[])
    patch_repo(repo)

    payload = await _lifecycle(repo)

    assert payload["degraded_reason"] == "no_fact_rows"
    assert payload["window"]["samples"] == 0
    assert payload["total"] == 0


async def test_episode_carries_seal_quality_fields(patch_repo) -> None:
    last = _days(1)[-1]
    repo = FakeRepo(
        latest=last,
        trade_dates=[last],
        facts=[
            _fact(
                last,
                "AAA",
                seal_time="09:25:00",
                seal_fund=200_000_000.0,
                circ_mv=1_000_000.0,  # 万元 → 200e6 / (1e6 * 1e4) = 0.02
                break_count=2,
            )
        ],
    )
    patch_repo(repo)

    payload = await _lifecycle(repo)
    episode = payload["episodes"][0]

    assert episode["episode_id"] == f"AAA:{last.isoformat()}"
    assert episode["seal_time_first"] == "09:25:00"
    assert episode["seal_fund_latest"] == 200_000_000.0
    assert episode["seal_ratio_latest"] == pytest.approx(0.02)
    assert episode["break_count_total"] == 2
    assert episode["still_hot"] is True
    assert episode["age"] == 0


# ── 异动 ──────────────────────────────────────────────────────────────────


def _movers_repo(*, with_gap: bool) -> tuple[FakeRepo, list[date]]:
    days = _days(4)
    d0, d3 = days[0], days[-1]
    facts = [
        _fact(d0, "REVIVED", streak=1),
        _fact(d3, "SPACE", streak=5),
        _fact(d3, "PROMO", streak=3),
        _fact(d3, "FIRST", streak=1),
        _fact(d3, "REVIVED", streak=1),
        _fact(d3, "BROKEN", is_lu=False, is_zb=True),
        _fact(d3, "DROPPED", is_lu=False, prev_is_lu=True),
        _fact(d3, "OTHER", is_lu=False),
    ]
    if not with_gap:
        facts.extend([_fact(days[1], "FILLER"), _fact(days[2], "FILLER")])
    return FakeRepo(latest=d3, trade_dates=days, facts=facts), days


async def test_movers_groups_and_counts(patch_repo) -> None:
    repo, days = _movers_repo(with_gap=False)
    patch_repo(repo)

    payload = await _movers(repo)

    assert payload["as_of"] == days[-1]
    assert payload["as_of_prev"] == days[-2]
    assert payload["direction"] == "up"
    assert payload["source"] == "local_calc"
    assert payload["counts"] == {
        "space": 1,
        "promoted": 1,
        "first": 1,
        "revived": 1,
        "broken": 1,
        "dropped": 1,
    }
    assert [item["symbol"] for item in payload["groups"]["space"]] == ["SPACE"]
    assert [item["symbol"] for item in payload["groups"]["promoted"]] == ["PROMO"]
    assert [item["symbol"] for item in payload["groups"]["first"]] == ["FIRST"]
    assert [item["symbol"] for item in payload["groups"]["revived"]] == ["REVIVED"]
    assert [item["symbol"] for item in payload["groups"]["broken"]] == ["BROKEN"]
    assert [item["symbol"] for item in payload["groups"]["dropped"]] == ["DROPPED"]
    assert payload["groups"]["space"][0]["streak"] == 5
    assert payload["groups"]["space"][0]["seal_ratio"] == pytest.approx(0.02)
    assert payload["groups"]["promoted"][0]["prev_streak"] == 2
    assert payload["missing_dates"] == []
    assert payload["degraded_reason"] is None


async def test_movers_reports_facts_gap_and_missing_dates(patch_repo) -> None:
    repo, days = _movers_repo(with_gap=True)
    patch_repo(repo)

    payload = await _movers(repo)

    assert payload["missing_dates"] == days[1:3]
    assert payload["degraded_reason"] == "facts_gap"
    assert payload["counts"]["space"] == 1


async def test_movers_limit_truncates_each_group(patch_repo) -> None:
    days = _days(3)
    last = days[-1]
    facts = [_fact(last, f"LU{i}", streak=5) for i in range(3)]
    repo = FakeRepo(latest=last, trade_dates=days, facts=facts)
    patch_repo(repo)

    payload = await _movers(repo, limit=2)

    assert payload["counts"]["space"] == 3
    assert len(payload["groups"]["space"]) == 2


async def test_movers_date_not_found_returns_empty_groups(patch_repo) -> None:
    repo, days = _movers_repo(with_gap=False)
    patch_repo(repo)
    requested = days[0] - timedelta(days=10)

    payload = await _movers(repo, trade_date=requested)

    assert payload["as_of"] == requested
    assert payload["degraded_reason"] == "date_not_found"
    assert payload["as_of_prev"] is None
    assert payload["missing_dates"] == []
    assert all(count == 0 for count in payload["counts"].values())
    assert all(items == [] for items in payload["groups"].values())


async def test_movers_without_latest_date_is_no_fact_rows(patch_repo) -> None:
    repo = FakeRepo(latest=None)
    patch_repo(repo)

    payload = await _movers(repo)

    assert payload["as_of"] is None
    assert payload["degraded_reason"] == "no_fact_rows"
    assert all(count == 0 for count in payload["counts"].values())


# ── 路由契约（直接 await 端点）───────────────────────────────────────────────


async def test_lifecycle_endpoint_serialises(patch_repo) -> None:
    last = _days(1)[-1]
    patch_repo(FakeRepo(latest=last, trade_dates=[last], facts=[_fact(last, "AAA", streak=2)]))

    out = await lifecycle_api.get_lifecycle_endpoint(
        db=object(),  # type: ignore[arg-type]
        days=45,
        stage="all",
        min_boards=1,
        limit=200,
        sort="hot",
        direction="up",
    )

    assert isinstance(out, LifecycleOut)
    assert out.as_of == last
    assert out.direction == "up"
    assert out.total == 1
    assert out.window.days == 45
    assert out.window.samples == 1
    assert out.buckets[0].key == "0-3d"
    assert out.episodes[0].symbol == "AAA"
    assert out.episodes[0].start_date == last
    assert out.degraded_reason is None


async def test_lifecycle_endpoint_down_direction_uses_down_repo(patch_repo, monkeypatch) -> None:
    """`direction=down` 读跌停事实表，并原样透传方向（不再是 501）。"""
    last = _days(1)[-1]
    patch_repo(FakeRepo(latest=None))  # 涨停表空：若误读 up 会得到 degraded_reason
    # 跌停事实的列名与涨停不同（is_dt / is_open / prev_is_dt），必须用真实形状：
    # 拿涨停形状去喂跌停路径，映射会以 KeyError 的方式"红得莫名其妙"。
    down_fact = {
        "trade_date": last,
        "symbol": "BBB",
        "name": "BBB",
        "is_dt": True,
        "is_open": False,
        "prev_is_dt": False,
        "streak": 1,
    }
    down_repo = FakeRepo(latest=last, trade_dates=[last], facts=[down_fact])
    down_repo.latest_limit_down_stock_date = down_repo.latest_limit_up_stock_date  # type: ignore[attr-defined]
    down_repo.list_limit_down_stock_facts_in_range = (  # type: ignore[attr-defined]
        down_repo.list_limit_up_stock_facts_in_range
    )
    monkeypatch.setattr(svc, "limit_down_repo", down_repo)

    out = await lifecycle_api.get_lifecycle_endpoint(  # type: ignore[arg-type]
        db=object(), direction="down", days=45, stage="all", min_boards=1, limit=200, sort="hot"
    )

    assert isinstance(out, LifecycleOut)
    assert out.direction == "down"
    assert out.as_of == last
    assert [e.symbol for e in out.episodes] == ["BBB"]


async def test_lifecycle_endpoint_invalid_days_is_422(patch_repo) -> None:
    last = _days(1)[-1]
    patch_repo(FakeRepo(latest=last, trade_dates=[last], facts=[_fact(last, "AAA")]))

    with pytest.raises(HTTPException) as exc_info:
        await lifecycle_api.get_lifecycle_endpoint(db=object(), days=20)  # type: ignore[arg-type]

    assert exc_info.value.status_code == 422
    assert "days must be one of" in str(exc_info.value.detail)


async def test_movers_endpoint_serialises(patch_repo) -> None:
    repo, days = _movers_repo(with_gap=False)
    patch_repo(repo)

    out = await lifecycle_api.get_movers_endpoint(
        db=object(),  # type: ignore[arg-type]
        date=None,
        limit=40,
        mode="close",
    )

    assert isinstance(out, MoversOut)
    assert out.as_of == days[-1]
    assert out.as_of_prev == days[-2]
    assert out.source == "local_calc"
    assert out.counts.space == 1
    assert out.groups.dropped[0].symbol == "DROPPED"
    assert out.missing_dates == []


async def test_movers_endpoint_accepts_iso_date(patch_repo) -> None:
    repo, days = _movers_repo(with_gap=False)
    patch_repo(repo)

    out = await lifecycle_api.get_movers_endpoint(
        db=object(),  # type: ignore[arg-type]
        date=days[-1].isoformat(),
        limit=40,
        mode="close",
    )

    assert out.as_of == days[-1]


async def test_movers_endpoint_invalid_date_is_400(patch_repo) -> None:
    patch_repo(FakeRepo(latest=None))

    with pytest.raises(HTTPException) as exc_info:
        await lifecycle_api.get_movers_endpoint(db=object(), date="not-a-date")  # type: ignore[arg-type]

    assert exc_info.value.status_code == 400


async def test_movers_endpoint_intraday_mode_uses_pool(patch_repo, monkeypatch) -> None:
    """`mode=intraday` 读东财涨停池：`source` 与 `degraded_reason` 必须自曝盘中口径。

    盘中池没有历史窗口 → 首板/回归无法区分、断板组恒空，只能给 `intraday_partial`；
    若把盘中结果伪装成 `local_calc`，复盘时无法分辨哪一行是时点快照。
    """
    patch_repo(FakeRepo(latest=None))
    pool = [
        {
            "symbol": "AAA",
            "name": "AAA",
            "streak": 5,
            "seal_time": "09:25:00",
            "seal_fund": None,
            "break_count": 1,
        },
        {
            "symbol": "BBB",
            "name": "BBB",
            "streak": 1,
            "seal_time": "10:31:00",
            "seal_fund": None,
            "break_count": 0,
        },
    ]

    async def fake_pool(trade_date: str):
        return pool

    monkeypatch.setattr(
        intraday_lifecycle.intraday_sentiment_service, "fetch_intraday_pool", fake_pool
    )

    out = await lifecycle_api.get_movers_endpoint(  # type: ignore[arg-type]
        db=object(), mode="intraday", limit=40, direction="up", date=None
    )

    assert isinstance(out, MoversOut)
    assert out.source == "eastmoney_intraday"
    assert out.degraded_reason == "intraday_partial"
    assert out.intraday_fallback is False
    assert out.counts.space == 1 and out.counts.first == 1
    assert out.groups.space[0].symbol == "AAA"


async def test_movers_endpoint_intraday_falls_back_to_close(patch_repo, monkeypatch) -> None:
    """池不可用 → 回落收盘口径并标 `intraday_fallback`（不伪装成盘中态）。"""
    last = _days(1)[-1]
    patch_repo(FakeRepo(latest=last, trade_dates=[last], facts=[_fact(last, "AAA")]))

    async def fake_pool(trade_date: str):
        return None

    monkeypatch.setattr(
        intraday_lifecycle.intraday_sentiment_service, "fetch_intraday_pool", fake_pool
    )

    out = await lifecycle_api.get_movers_endpoint(  # type: ignore[arg-type]
        db=object(), mode="intraday", limit=40, direction="up", date=None
    )

    assert out.intraday_fallback is True
    assert out.source == "local_calc"
    assert out.as_of == last


# ── 溢价统计端点 ───────────────────────────────────────────────────────────


async def test_premium_stats_endpoint_serialises_service_payload(patch_repo) -> None:
    days = _days(3)
    repo = FakeRepo(
        latest=days[-1],
        trade_dates=days,
        facts=[_fact(days[-1], "AAA")],
        outcomes=[_outcome(days[0]), _outcome(days[1], symbol="000002", streak=2)],
    )
    patch_repo(repo)

    out = await lifecycle_api.get_premium_stats_endpoint(
        db=object(),  # type: ignore[arg-type]
        cache=None,
        days=120,
    )

    assert isinstance(out, PremiumStatsOut)
    assert out.as_of == days[-1]
    # 窗口自描述只报被采样的 days 天（列表末项只提供"次日"）。
    assert out.window.days == 120
    assert out.window.samples == 2
    assert out.window.start == days[0]
    assert out.window.end == days[1]
    assert len(out.seal_buckets) == 5
    assert len(out.board_buckets) == 4
    assert len(out.cells) == 20
    assert out.samples == 2
    assert out.overall.n == 2
    assert out.overall.open_win_rate == 1.0
    assert out.overall.low_sample is True  # n < 20
    assert out.degraded_reason is None


async def test_premium_stats_endpoint_invalid_days_is_422(patch_repo) -> None:
    repo = FakeRepo(latest=None)
    patch_repo(repo)

    with pytest.raises(HTTPException) as exc_info:
        await lifecycle_api.get_premium_stats_endpoint(
            db=object(),  # type: ignore[arg-type]
            cache=None,
            days=999,
        )

    assert exc_info.value.status_code == 422
    assert "days must be within" in str(exc_info.value.detail)
