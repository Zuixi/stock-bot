"""`watchlist_market_service.get_market_status` 单测（无 DB、无 HTTP）。

打桩面只有两处：`watchlist_service.list_user_watchlists`（自选从哪来）与
`limit_up_repo`（事实窗口从哪来）。episode 折叠用**真实** `lifecycle_core.build_episodes`
——把它也打桩会让「同股多轮取最近一轮」这条口径失去覆盖。
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

import pytest

from app.schemas.watchlist import (
    WatchlistItemOut,
    WatchlistOut,
    WatchMarketStatusOut,
)
from app.services import watchlist_market_service as svc

#: 一个完整的「有行情」交易日窗口（2026-11-02 ~ 2026-11-06）。
DATES = [
    date(2026, 11, 2),
    date(2026, 11, 3),
    date(2026, 11, 4),
    date(2026, 11, 5),
    date(2026, 11, 6),
]
AS_OF = DATES[-1]
_NOW = datetime(2026, 11, 6, 15, 30)


def _fact(
    trade_date: date,
    symbol: str,
    *,
    name: str | None = None,
    is_lu: bool = False,
    is_zb: bool = False,
    prev_is_lu: bool = False,
    streak: int = 0,
    seal_time: str | None = None,
    seal_fund: float | None = None,
    circ_mv: float | None = None,
) -> dict[str, Any]:
    """事实行（形状与 `limit_up_repo.list_limit_up_stock_facts_in_range` 的窄投影一致）。"""
    return {
        "trade_date": trade_date,
        "symbol": symbol,
        "name": name or f"名字{symbol}",
        "is_lu": is_lu,
        "is_zb": is_zb,
        "prev_is_lu": prev_is_lu,
        "streak": streak,
        "seal_time": seal_time,
        "seal_fund": seal_fund,
        "break_count": None,
        "circ_mv": circ_mv,
    }


def _watchlist(
    *entries: str | tuple[str, str | None],
    watchlist_id: uuid.UUID | None = None,
    name: str = "默认",
    is_default: bool = True,
) -> WatchlistOut:
    """自选表；条目可写成 `"600000"` 或 `("600000", "核心仓")`。"""
    wid = watchlist_id or uuid.uuid4()
    items = []
    for entry in entries:
        symbol, notes = (entry, None) if isinstance(entry, str) else entry
        items.append(
            WatchlistItemOut(
                id=uuid.uuid4(),
                watchlist_id=wid,
                symbol=symbol,
                notes=notes,
                created_at=_NOW,
                updated_at=_NOW,
            )
        )
    return WatchlistOut(
        id=wid,
        user_id=uuid.uuid4(),
        name=name,
        is_default=is_default,
        items=items,
        created_at=_NOW,
        updated_at=_NOW,
    )


class _FakeRepo:
    """`limit_up_repo` 的替身：只实现本服务真正用到的三个读面。"""

    def __init__(
        self,
        *,
        as_of: date | None,
        dates: list[date],
        facts: list[dict[str, Any]],
    ) -> None:
        self.as_of = as_of
        self.dates = sorted(dates)
        self.facts = facts
        self.calls: list[tuple[Any, ...]] = []

    async def latest_limit_up_stock_date(self, db: Any) -> date | None:
        self.calls.append(("as_of",))
        return self.as_of

    async def list_recent_trade_dates(self, db: Any, as_of: date, limit: int) -> list[date]:
        self.calls.append(("dates", as_of, limit))
        return [d for d in self.dates if d <= as_of][-limit:]

    async def list_limit_up_stock_facts_in_range(
        self, db: Any, start: date, end: date
    ) -> list[dict[str, Any]]:
        self.calls.append(("facts", start, end))
        return [f for f in self.facts if start <= f["trade_date"] <= end]


def _install(
    monkeypatch: pytest.MonkeyPatch,
    *,
    watchlists: list[WatchlistOut],
    as_of: date | None = AS_OF,
    dates: list[date] | None = None,
    facts: list[dict[str, Any]] | None = None,
) -> _FakeRepo:
    async def fake_list_user_watchlists(db: Any, cache: Any, user_id: Any) -> list[WatchlistOut]:
        assert user_id is not None
        return watchlists

    repo = _FakeRepo(
        as_of=as_of,
        dates=DATES if dates is None else dates,
        facts=facts or [],
    )
    monkeypatch.setattr(svc.watchlist_service, "list_user_watchlists", fake_list_user_watchlists)
    # 整模块替换（不是逐个函数）：漏打桩的新调用会 AttributeError 而不是静默走真库。
    monkeypatch.setattr(svc, "limit_up_repo", repo)
    return repo


async def _run(*, mode: str = "close") -> dict[str, Any]:
    return await svc.get_market_status(None, None, uuid.uuid4(), mode=mode)


def _items(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["symbol"]: item for item in payload["items"]}


# ── 空态与降级 ──────────────────────────────────────────────────────────────


async def test_empty_watchlist_reports_no_watchlist(monkeypatch: pytest.MonkeyPatch) -> None:
    """无自选 → `no_watchlist`（as_of 仍报事实表最近日，便于前端说明窗口）。"""
    _install(monkeypatch, watchlists=[])

    payload = await _run()

    assert payload == {
        "as_of": AS_OF,
        "source": "local_calc",
        "items": [],
        "changed_count": 0,
        "degraded_reason": "no_watchlist",
    }


async def test_no_fact_rows_still_returns_every_watched_symbol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """事实表空（回补未跑）时用户仍必须看见自己的代码，只是状态为 none。"""
    _install(
        monkeypatch,
        watchlists=[_watchlist(("600000", "核心仓"), "000001")],
        as_of=None,
        dates=[],
    )

    payload = await _run()

    assert payload["as_of"] is None
    assert payload["degraded_reason"] == "no_fact_rows"
    assert payload["changed_count"] == 0
    assert [item["symbol"] for item in payload["items"]] == ["600000", "000001"]
    for item in payload["items"]:
        assert item["status"] == "none"
        assert item["streak"] == 0
        assert item["seal_time"] is None
        assert item["seal_ratio"] is None
        assert item["changed"] is None
        assert item["last_limit_up"] is None
        assert item["episode"] is None
    assert payload["items"][0]["note"] == "核心仓"


# ── 状态映射 ────────────────────────────────────────────────────────────────


async def test_status_mapping(monkeypatch: pytest.MonkeyPatch) -> None:
    facts = [
        _fact(AS_OF, "600000", is_lu=True, streak=2, seal_time="09:31:00"),
        _fact(AS_OF, "000001", is_zb=True, prev_is_lu=True),
        _fact(AS_OF, "600519", prev_is_lu=True),
        # 当日有事实行但既非涨停也非炸板/断板 → none（行本身只说明「在候选集里」）
        _fact(AS_OF, "300750"),
    ]
    _install(
        monkeypatch,
        watchlists=[_watchlist("600000", "000001", "600519", "300750", "000002")],
        facts=facts,
    )

    payload = await _run()
    items = _items(payload)

    assert items["600000"]["status"] == "limit_up"
    assert items["600000"]["streak"] == 2
    assert items["000001"]["status"] == "broken"
    assert items["600519"]["status"] == "dropped"
    assert items["300750"]["status"] == "none"
    # 无任何事实行 → none / streak 0（缺失 ≠ 0 板）
    assert items["000002"]["status"] == "none"
    assert items["000002"]["streak"] == 0
    assert payload["degraded_reason"] is None


# ── 异动分类 ────────────────────────────────────────────────────────────────


async def test_changed_classification_including_new_vs_revived_and_promoted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    facts = [
        # promoted：当日 ≥2 板
        _fact(AS_OF, "600000", is_lu=True, streak=3),
        # new：当日首板，且窗口内此前没有 is_lu 行
        _fact(AS_OF, "000001", is_lu=True, streak=1),
        # revived：当日首板，但窗口内此前涨停过（11-03）
        _fact(DATES[1], "600519", is_lu=True, streak=2),
        _fact(AS_OF, "600519", is_lu=True, streak=1),
        # broken：炸板
        _fact(AS_OF, "300750", is_zb=True),
        # dropped：昨日涨停今日断板
        _fact(AS_OF, "000002", prev_is_lu=True),
        # 当日无事实行 → changed 恒 None（哪怕窗口内涨停过）
        _fact(DATES[1], "002594", is_lu=True, streak=1),
    ]
    _install(
        monkeypatch,
        watchlists=[_watchlist("600000", "000001", "600519", "300750", "000002", "002594")],
        facts=facts,
    )

    payload = await _run()
    items = _items(payload)

    assert items["600000"]["changed"] == "promoted"
    assert items["000001"]["changed"] == "new"
    assert items["600519"]["changed"] == "revived"
    assert items["300750"]["changed"] == "broken"
    assert items["000002"]["changed"] == "dropped"
    assert items["002594"]["changed"] is None
    assert items["002594"]["status"] == "none"
    assert items["002594"]["last_limit_up"] == DATES[1]
    assert payload["changed_count"] == 5


# ── 封单比口径 ──────────────────────────────────────────────────────────────


async def test_seal_ratio_uses_circ_mv_in_wan_yuan(monkeypatch: pytest.MonkeyPatch) -> None:
    """`circ_mv` 是**万元**：1 万元封单 / 100 万元流通市值 = 0.01（不是 100）。"""
    _install(
        monkeypatch,
        watchlists=[_watchlist("600000", "000001", "600519")],
        facts=[
            _fact(AS_OF, "600000", is_lu=True, streak=1, seal_fund=10_000.0, circ_mv=100.0),
            # 只有封单、没有流通市值 → None（缺值绝不填 0）
            _fact(AS_OF, "000001", is_lu=True, streak=1, seal_fund=10_000.0),
            # 流通市值为 0（脏数据）→ None，不做除零
            _fact(AS_OF, "600519", is_lu=True, streak=1, seal_fund=10_000.0, circ_mv=0.0),
        ],
    )

    payload = await _run()
    items = _items(payload)

    assert items["600000"]["seal_ratio"] == pytest.approx(0.01)
    assert items["000001"]["seal_ratio"] is None
    assert items["600519"]["seal_ratio"] is None


# ── 排序与计数 ──────────────────────────────────────────────────────────────


async def test_ordering_changed_first_then_streak_then_last_limit_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    facts = [
        # 异动 + 3 板
        _fact(AS_OF, "600000", is_lu=True, streak=3),
        # 异动 + 1 板（new）
        _fact(AS_OF, "000002", is_lu=True, streak=1),
        # 无异动、无当日行，最近涨停 11-05
        _fact(DATES[3], "000001", is_lu=True, streak=1),
        # 无异动、无当日行，最近涨停 11-04
        _fact(DATES[2], "000003", is_lu=True, streak=1),
        # 完全没涨停过
        _fact(AS_OF, "600001"),
    ]
    _install(
        monkeypatch,
        watchlists=[_watchlist("600001", "000003", "000001", "000002", "600000")],
        facts=facts,
    )

    payload = await _run()

    assert [item["symbol"] for item in payload["items"]] == [
        "600000",  # changed + streak 3
        "000002",  # changed + streak 1
        "000001",  # 无异动，last_limit_up 更新（11-05）
        "000003",  # 无异动，last_limit_up 11-04
        "600001",  # 无异动、无 last_limit_up（None 排最后）
    ]
    assert payload["changed_count"] == 2


# ── 去重与 episode ─────────────────────────────────────────────────────────


async def test_dedupes_symbol_across_watchlists_keeping_first_seen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_id = uuid.uuid4()
    _install(
        monkeypatch,
        watchlists=[
            _watchlist(("600000", "核心仓"), watchlist_id=first_id, name="A"),
            _watchlist(("600000", "另一张表的备注"), "000001", watchlist_id=uuid.uuid4(), name="B"),
        ],
        facts=[_fact(AS_OF, "600000", is_lu=True, streak=1)],
    )

    payload = await _run()
    items = payload["items"]

    assert [item["symbol"] for item in items] == ["600000", "000001"]
    assert items[0]["note"] == "核心仓"
    assert items[0]["watchlist_id"] == str(first_id)
    assert payload["changed_count"] == 1


async def test_picks_latest_episode_and_projects_contract_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同股两轮（11-02 / 11-04，中间 11-03 无该股事实）→ 取 `end_date` 最大的一轮。"""
    facts = [
        _fact(DATES[0], "600000", is_lu=True, streak=1),
        _fact(DATES[2], "600000", is_lu=True, streak=1),
        # 11-03 只有 000001 有事实行 → 600000 的 11-02 / 11-04 被断成两轮
        _fact(DATES[1], "000001", is_zb=True),
        # 当日（11-06）无事实行：状态 none，但 episode 仍回最近一轮
        _fact(DATES[2], "000001", is_lu=True, streak=2),
    ]
    _install(
        monkeypatch,
        watchlists=[_watchlist("600000", "000001")],
        dates=DATES[:3],
        facts=facts,
    )

    payload = await _run()
    items = _items(payload)

    # fact_dates = [11-02, 11-03, 11-04] → 11-04 那轮 days=1 / boards=1 / age=0
    assert items["600000"]["episode"] == {
        "start_date": DATES[2],
        "days": 1,
        "boards": 1,
        "max_streak": 1,
        "age": 0,
        "stage": "first",
    }
    assert items["000001"]["status"] == "none"
    assert items["000001"]["episode"] is not None
    assert items["000001"]["episode"]["start_date"] == DATES[1]
    assert items["000001"]["episode"]["days"] == 2
    assert items["000001"]["episode"]["max_streak"] == 2
    assert items["000001"]["episode"]["stage"] == "board"


async def test_payload_validates_against_response_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    """服务 dict 直接喂 pydantic（路由层就是这么用的），日期字段不得需要手工转 ISO。"""
    _install(
        monkeypatch,
        watchlists=[_watchlist(("600000", "核心仓"))],
        facts=[
            _fact(
                AS_OF,
                "600000",
                is_lu=True,
                streak=2,
                seal_time="09:31:00",
                seal_fund=10_000.0,
                circ_mv=100.0,
            )
        ],
    )

    payload = await _run()
    out = WatchMarketStatusOut.model_validate(payload)

    assert out.as_of == AS_OF
    assert out.degraded_reason is None
    assert out.items[0].status == "limit_up"
    assert out.items[0].changed == "promoted"
    assert out.items[0].last_limit_up == AS_OF
    assert out.items[0].episode is not None
    assert out.items[0].episode.start_date == AS_OF


# ── 窗口口径回归（2026-12 review）──────────────────────────────────────────


async def test_episode_uses_market_trade_dates_not_watched_facts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """单只自选在窗口末端无事实：age 必须按市场交易日算，不得回退成 0。

    修复前 `build_episodes` 的窗口由「自选过滤后的事实日」推导：该票只在 11-02 有行，
    `dates` 就只剩 [11-02]，于是 end==dates[-1] → age=0 / still_hot=true。
    """
    facts = [
        _fact(DATES[0], "600000", is_lu=True, streak=1),
        # 窗口内其余交易日只有别的票有事实：市场窗口完整，600000 之后再无 hot 日
        *[_fact(d, "000001", is_lu=True, streak=i + 1) for i, d in enumerate(DATES[1:])],
    ]
    _install(monkeypatch, watchlists=[_watchlist("600000")], dates=DATES, facts=facts)

    payload = await _run()
    episode = _items(payload)["600000"]["episode"]

    assert episode is not None
    assert episode["start_date"] == DATES[0]
    assert episode["age"] == 4, "11-02 → 11-06 是 4 个交易日；按自选事实日推导会得到 0"


# ── 盘中 overlay（2026-12 review）──────────────────────────────────────────


async def test_intraday_overlay_recomputes_every_item_for_today(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """盘中池覆盖后，池外标的不得保留昨日的 status/streak（as_of 已变成今天）。"""
    facts = [
        _fact(DATES[3], "600000", is_lu=True, streak=3),
        _fact(DATES[3], "000001", is_lu=True, streak=1),
        _fact(DATES[1], "000001", is_lu=True, streak=1),
    ]
    _install(
        monkeypatch,
        watchlists=[_watchlist("600000", "000001")],
        as_of=DATES[3],
        dates=DATES,
        facts=facts,
    )
    pool = [
        {
            "symbol": "600000",
            "streak": 4,
            "seal_time": "09:31:00",
        }
    ]

    async def fake_pool(trade_date: str) -> list[dict[str, Any]]:
        return pool

    monkeypatch.setattr(svc.intraday_lifecycle, "fetch_pool_facts", fake_pool)
    monkeypatch.setattr(svc.limit_up_service, "_now_sh", lambda: datetime(2026, 11, 6, 10, 0))

    payload = await _run(mode="intraday")
    items = _items(payload)

    assert payload["as_of"] == DATES[4]
    assert payload["source"] == "eastmoney_intraday"
    assert payload["degraded_reason"] == "intraday_partial"
    assert payload["intraday_fallback"] is False
    # 池内：今日封板，streak 用盘中值，changed 按今日重算
    assert items["600000"]["status"] == "limit_up"
    assert items["600000"]["streak"] == 4
    assert items["600000"]["seal_time"] == "09:31:00"
    assert items["600000"]["seal_ratio"] is None
    assert items["600000"]["changed"] == "promoted"
    # 此刻在板 → 「最后涨停日」就是今天，不得沿用底稿的昨日
    assert items["600000"]["last_limit_up"] == DATES[4]
    # 池外：昨日封板、今日不在池 → dropped，且不得沿用昨日 streak
    assert items["000001"]["status"] == "dropped"
    assert items["000001"]["streak"] == 0
    assert items["000001"]["seal_time"] is None
    assert items["000001"]["changed"] == "dropped"
    # 今天没封板，最后涨停日仍是昨天（真实历史，不改写）
    assert items["000001"]["last_limit_up"] == DATES[3]
    assert payload["changed_count"] == 2
