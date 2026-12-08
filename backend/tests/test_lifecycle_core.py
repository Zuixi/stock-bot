"""生命周期核心纯函数单测——无 DB、无网络、无 monkeypatch。"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pytest

from app.services.lifecycle_core import (
    AGE_BUCKETS,
    SORTS,
    Episode,
    build_age_buckets,
    build_episodes,
    diff_movers,
    seal_ratio,
    sort_episodes,
)

D0 = date(2026, 1, 5)  # 周一


def days(n: int, start: date = D0) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


def fact(d: date, symbol: str = "000001.SZ", name: str = "平安银行", **kw: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "trade_date": d,
        "symbol": symbol,
        "name": name,
        "is_lu": False,
        "is_zb": False,
        "prev_is_lu": False,
        "streak": 0,
        "seal_time": None,
        "seal_fund": None,
        "break_count": None,
        "circ_mv": None,
    }
    row.update(kw)
    return row


def ep(symbol: str, **kw: Any) -> Episode:
    base: dict[str, Any] = {
        "name": symbol,
        "start_date": D0,
        "end_date": D0,
        "days": 1,
        "boards": 1,
        "broken_days": 0,
        "dropped_days": 0,
        "max_streak": 1,
        "stage": "first",
        "still_hot": False,
        "age": 0,
        "seal_time_first": None,
        "seal_fund_latest": None,
        "seal_ratio_latest": None,
        "break_count_total": None,
    }
    base.update(kw)
    return Episode(symbol=symbol, **base)


# --------------------------------------------------------------------------- 1. 切分


def test_episode_split_on_one_day_gap() -> None:
    ds = days(6)
    facts = [
        fact(ds[0], is_lu=True, streak=1),
        fact(ds[1], is_lu=True, streak=2),
        # ds[2] 断档 → 新 episode
        fact(ds[3], is_lu=True, streak=1),
        fact(ds[4], is_lu=True, streak=2),
        fact(ds[5], is_lu=True, streak=3),
    ]
    episodes = build_episodes(facts, ds)
    assert len(episodes) == 2
    first, second = episodes
    assert (first.start_date, first.end_date, first.days) == (ds[0], ds[1], 2)
    assert (second.start_date, second.end_date, second.days) == (ds[3], ds[5], 3)
    assert first.still_hot is False
    assert second.still_hot is True


def test_floating_input_order_does_not_matter() -> None:
    ds = days(4)
    facts = [
        fact(ds[1], "A", is_lu=True, streak=2),
        fact(ds[0], "B", is_lu=True, streak=1),
        fact(ds[3], "A", is_lu=True, streak=4),
        fact(ds[2], "A", is_lu=True, streak=3),
        fact(ds[1], "B", is_lu=True, streak=2),
        fact(ds[2], "B", is_lu=True, streak=3),
    ]
    episodes = build_episodes(facts, ds)
    by_symbol = {e.symbol: e for e in episodes}
    assert by_symbol["A"].start_date == ds[1] and by_symbol["A"].end_date == ds[3]
    assert by_symbol["A"].boards == 3
    assert by_symbol["B"].boards == 3


def test_weekend_is_not_a_gap_when_dates_are_trading_days() -> None:
    friday = date(2026, 1, 9)
    monday = date(2026, 1, 12)
    tuesday = date(2026, 1, 13)
    ds = [friday, monday, tuesday]
    facts = [
        fact(friday, is_lu=True, streak=1),
        fact(monday, is_lu=True, streak=2),
    ]
    episodes = build_episodes(facts, ds)
    assert len(episodes) == 1
    assert episodes[0].days == 2
    assert episodes[0].age == 1  # 之后还有周二
    assert episodes[0].still_hot is False


def test_facts_outside_window_are_ignored() -> None:
    ds = days(2)
    facts = [fact(date(2025, 12, 31), is_lu=True, streak=9), fact(ds[0], is_lu=True, streak=1)]
    episodes = build_episodes(facts, ds)
    assert len(episodes) == 1
    assert episodes[0].max_streak == 1


# --------------------------------------------------------------------------- 2. 计数与 stage


def test_boards_broken_dropped_and_stage() -> None:
    ds = days(6)
    facts = [
        fact(ds[0], "A", is_lu=True, streak=1, seal_time="09:45:00"),
        fact(ds[1], "A", is_lu=True, streak=2),
        fact(ds[2], "A", is_lu=True, streak=3),
        fact(ds[3], "A", is_zb=True, prev_is_lu=True),
        fact(ds[4], "A", prev_is_lu=True),
        # 各 stage 的单日样本（都在最后一天，便于断言）
        fact(ds[5], "BOARD", is_lu=True, streak=2),
        fact(ds[5], "FIRST", is_lu=True, streak=1),
        fact(ds[5], "BROKEN", is_zb=True, prev_is_lu=True),
        fact(ds[5], "DROPPED", prev_is_lu=True),
        fact(ds[5], "SILENT"),
    ]
    by_symbol = {e.symbol: e for e in build_episodes(facts, ds)}

    a = by_symbol["A"]
    assert a.days == 5
    assert a.boards == 3
    assert a.broken_days == 1
    assert a.dropped_days == 1
    assert a.max_streak == 3
    assert a.stage == "dropped"

    assert by_symbol["BOARD"].stage == "board"
    assert by_symbol["FIRST"].stage == "first"
    assert by_symbol["BROKEN"].stage == "broken"
    assert by_symbol["DROPPED"].stage == "dropped"
    assert by_symbol["SILENT"].stage == "silent"


def test_stage_follows_last_fact_of_episode() -> None:
    ds = days(3)
    facts = [
        fact(ds[0], "A", is_lu=True, streak=3),
        fact(ds[1], "A", is_zb=True),
        fact(ds[2], "A", prev_is_lu=True),
    ]
    (episode,) = build_episodes(facts, ds)
    assert episode.max_streak == 3
    assert episode.boards == 1
    assert episode.stage == "dropped"


# --------------------------------------------------------------------------- 3. still_hot / age


def test_still_hot_and_age() -> None:
    ds = days(5)
    facts = [
        fact(ds[0], "COLD", is_lu=True, streak=1),
        fact(ds[0], "HOT", is_lu=True, streak=2),
        fact(ds[4], "HOT", is_lu=True, streak=3),
    ]
    by_symbol = {e.symbol: e for e in build_episodes(facts, ds)}
    assert by_symbol["COLD"].still_hot is False
    assert by_symbol["COLD"].age == 4
    assert by_symbol["HOT"].still_hot is True
    assert by_symbol["HOT"].age == 0


# --------------------------------------------------------------------------- 4. 封板质量


def test_seal_fields_and_break_count() -> None:
    ds = days(3)
    facts = [
        fact(
            ds[0],
            "A",
            is_lu=True,
            streak=1,
            seal_time="14:30:00",
            seal_fund=5000,
            circ_mv=100000,
            break_count=None,
        ),
        fact(
            ds[1],
            "A",
            is_lu=True,
            streak=2,
            seal_time="09:35:00",
            seal_fund=8000,
            circ_mv=200000,
            break_count=None,
        ),
        # 非涨停行，break_count 有值但 episode 内全为 None 的另一只
        fact(ds[2], "A", prev_is_lu=True, break_count=None),
        fact(ds[0], "B", is_lu=True, streak=1, break_count=2),
        fact(ds[1], "B", is_lu=True, streak=2, break_count=None),
        fact(ds[2], "B", is_lu=True, streak=3, break_count=3),
    ]
    by_symbol = {e.symbol: e for e in build_episodes(facts, ds)}

    a = by_symbol["A"]
    assert a.seal_time_first == "09:35:00"
    assert a.seal_fund_latest == 8000.0
    assert a.seal_ratio_latest == pytest.approx(8000.0 / (200000 * 10000))
    assert a.break_count_total is None

    b = by_symbol["B"]
    assert b.seal_fund_latest is None
    assert b.seal_ratio_latest is None
    assert b.break_count_total == 5


def test_seal_ratio_never_returns_zero_for_missing() -> None:
    assert seal_ratio(None, 100000) is None
    assert seal_ratio(5000, None) is None
    assert seal_ratio(5000, 0) is None
    assert seal_ratio(5000, 100000) == pytest.approx(5000 / (100000 * 10000))


def test_episode_id_and_as_dict_are_json_safe() -> None:
    ds = days(2)
    facts = [
        fact(ds[0], "000001.SZ", "平安银行", is_lu=True, streak=1),
        fact(ds[1], "000001.SZ", "平安银行", is_lu=True, streak=2, seal_fund=100, circ_mv=10000),
    ]
    (episode,) = build_episodes(facts, ds)
    assert episode.episode_id == f"000001.SZ:{ds[0].isoformat()}"
    payload = episode.as_dict()
    assert payload["episode_id"] == episode.episode_id
    assert payload["start_date"] == ds[0].isoformat()
    assert payload["end_date"] == ds[1].isoformat()
    assert payload["seal_fund_latest"] == 100.0
    json.dumps(payload)  # 不得抛 TypeError


# --------------------------------------------------------------------------- 5. 排序


def test_sorts_constant() -> None:
    assert SORTS == ("hot", "space", "fade", "new")


def test_sort_hot_puts_hot_first_and_none_last() -> None:
    episodes = [
        ep("COLD", still_hot=False, seal_time_first="09:00:00", seal_ratio_latest=0.9),
        ep("NONE", still_hot=True, seal_time_first=None, seal_ratio_latest=0.5, max_streak=9),
        ep("LATER", still_hot=True, seal_time_first="09:40:00", seal_ratio_latest=0.02),
        ep("EARLIER", still_hot=True, seal_time_first="09:30:00", seal_ratio_latest=0.01),
        ep("NORATIO", still_hot=True, seal_time_first="10:00:00", seal_ratio_latest=None),
    ]
    ordered = [e.symbol for e in sort_episodes(episodes, "hot")]
    assert ordered == ["EARLIER", "LATER", "NORATIO", "NONE", "COLD"]


def test_sort_space_tiebreaks() -> None:
    episodes = [
        ep("Z", max_streak=4, boards=2, start_date=days(1)[0]),
        ep("A", max_streak=4, boards=3, start_date=date(2026, 1, 6)),
        ep("B", max_streak=5, boards=1, start_date=date(2026, 1, 7)),
        ep("C", max_streak=4, boards=3, start_date=date(2026, 1, 7)),
    ]
    assert [e.symbol for e in sort_episodes(episodes, "space")] == ["B", "C", "A", "Z"]


def test_sort_fade() -> None:
    episodes = [
        ep("A", age=2, max_streak=3),
        ep("B", age=7, max_streak=1),
        ep("C", age=7, max_streak=4),
        ep("D", age=0, max_streak=9),
    ]
    assert [e.symbol for e in sort_episodes(episodes, "fade")] == ["C", "B", "A", "D"]


def test_sort_new() -> None:
    episodes = [
        ep("A", start_date=date(2026, 1, 5), boards=5),
        ep("B", start_date=date(2026, 1, 7), boards=1),
        ep("C", start_date=date(2026, 1, 7), boards=4),
    ]
    assert [e.symbol for e in sort_episodes(episodes, "new")] == ["C", "B", "A"]


def test_sort_unknown_raises() -> None:
    with pytest.raises(ValueError):
        sort_episodes([ep("A")], "sideways")


# --------------------------------------------------------------------------- 6. 年龄分桶


def test_age_buckets_order_and_counts() -> None:
    ages = [0, 3, 4, 7, 8, 15, 16, 30, 31]
    episodes = [ep(f"S{i}", age=a) for i, a in enumerate(ages)]
    buckets = build_age_buckets(episodes)
    assert [(b["key"], b["label"], b["count"]) for b in buckets] == [
        ("0-3d", "0-3日", 2),
        ("4-7d", "4-7日", 2),
        ("8-15d", "8-15日", 2),
        ("16-30d", "16-30日", 2),
        ("31d+", "31日以上", 1),
    ]
    assert [(b["key"], b["label"]) for b in buckets] == [
        (key, label) for key, label, _, _ in AGE_BUCKETS
    ]


def test_age_buckets_keep_empty_buckets() -> None:
    buckets = build_age_buckets([])
    assert [b["count"] for b in buckets] == [0, 0, 0, 0, 0]
    assert len(buckets) == len(AGE_BUCKETS)


# --------------------------------------------------------------------------- 7. diff_movers


def movers_fixture() -> tuple[list[dict[str, Any]], list[date]]:
    ds = days(4)
    last, prev = ds[3], ds[2]
    facts = [
        # space
        fact(
            last, "S1", is_lu=True, streak=4, seal_time="10:00:00", seal_fund=1000, circ_mv=100000
        ),
        # promoted（两只，验证组内 limit 与排序）
        fact(last, "P1", is_lu=True, streak=3, seal_time="09:40:00"),
        fact(last, "P2", is_lu=True, streak=2, seal_time="09:40:00"),
        # first：窗口内无更早涨停
        fact(last, "F1", is_lu=True, streak=1, seal_time="09:50:00"),
        # revived：窗口内有更早涨停
        fact(ds[1], "R1", is_lu=True, streak=2),
        fact(last, "R1", is_lu=True, streak=1, seal_time="09:30:00"),
        # broken（两只，验证 None-last）
        fact(last, "B1", is_zb=True, prev_is_lu=True, seal_time="09:31:00"),
        fact(last, "B2", is_zb=True, prev_is_lu=True, seal_time=None),
        # dropped（D1 有前一日 streak，D2 没有）
        fact(prev, "D1", is_lu=True, streak=2),
        fact(last, "D1", prev_is_lu=True),
        fact(last, "D2", prev_is_lu=True),
        # 不属于任何组
        fact(last, "X1"),
    ]
    return facts, ds


def test_diff_movers_groups_counts_and_fields() -> None:
    facts, ds = movers_fixture()
    result = diff_movers(facts, ds)

    assert set(result["groups"]) == {"space", "promoted", "first", "revived", "broken", "dropped"}
    assert result["counts"] == {
        "space": 1,
        "promoted": 2,
        "first": 1,
        "revived": 1,
        "broken": 2,
        "dropped": 2,
    }
    assert {name: len(items) for name, items in result["groups"].items()} == result["counts"]

    space = result["groups"]["space"][0]
    assert space["symbol"] == "S1"
    assert space["streak"] == 4
    assert space["seal_time"] == "10:00:00"
    assert space["seal_ratio"] == pytest.approx(1000 / (100000 * 10000))
    assert space["prev_streak"] == 3

    assert [i["symbol"] for i in result["groups"]["promoted"]] == ["P1", "P2"]
    assert [i["prev_streak"] for i in result["groups"]["promoted"]] == [2, 1]

    assert [i["symbol"] for i in result["groups"]["first"]] == ["F1"]
    assert result["groups"]["first"][0]["prev_streak"] is None

    assert [i["symbol"] for i in result["groups"]["revived"]] == ["R1"]
    assert result["groups"]["revived"][0]["prev_streak"] is None

    # broken: seal_time asc, None last
    assert [i["symbol"] for i in result["groups"]["broken"]] == ["B1", "B2"]
    # dropped: prev_streak desc
    assert [i["symbol"] for i in result["groups"]["dropped"]] == ["D1", "D2"]
    assert result["groups"]["dropped"][0]["prev_streak"] == 2
    assert result["groups"]["dropped"][1]["prev_streak"] == 0
    assert result["groups"]["dropped"][0]["streak"] == 0


def test_diff_movers_limit_is_per_group_but_counts_are_full() -> None:
    facts, ds = movers_fixture()
    result = diff_movers(facts, ds, limit=1)
    assert result["counts"]["promoted"] == 2
    assert result["counts"]["broken"] == 2
    assert all(len(items) == 1 for items in result["groups"].values())
    assert result["groups"]["promoted"][0]["symbol"] == "P1"
    assert result["groups"]["broken"][0]["symbol"] == "B1"


def test_diff_movers_first_streak_fields() -> None:
    ds = days(2)
    facts = [
        fact(ds[1], "F", is_lu=True, streak=1, seal_time=None, seal_fund=500, circ_mv=50000),
    ]
    item = diff_movers(facts, ds)["groups"]["first"][0]
    assert set(item) == {"symbol", "name", "streak", "seal_time", "seal_ratio", "prev_streak"}
    assert item["symbol"] == "F"
    assert item["name"] == "平安银行"
    assert item["streak"] == 1
    assert item["seal_time"] is None
    assert item["seal_ratio"] == pytest.approx(500 / (50000 * 10000))
    assert item["prev_streak"] is None


def test_diff_movers_silent_rows_are_not_grouped() -> None:
    ds = days(2)
    facts = [fact(ds[1], "X"), fact(ds[1], "Y", is_zb=False, prev_is_lu=False, is_lu=False)]
    result = diff_movers(facts, ds)
    assert all(items == [] for items in result["groups"].values())
    assert sum(result["counts"].values()) == 0


# --------------------------------------------------------------------------- 8. 空输入


def test_empty_inputs() -> None:
    assert build_episodes([], []) == []
    assert build_episodes([fact(D0, is_lu=True, streak=1)], []) == []
    assert build_episodes([], days(3)) == []

    result = diff_movers([], [])
    assert result["counts"] == {
        "space": 0,
        "promoted": 0,
        "first": 0,
        "revived": 0,
        "broken": 0,
        "dropped": 0,
    }
    assert result["groups"] == {name: [] for name in result["counts"]}
    assert diff_movers([fact(D0, is_lu=True, streak=9)], [])["groups"]["space"] == []


def test_hot_preset_ranks_today_stage_before_seal_quality() -> None:
    """`hot` 预设：今天还在板上的先看。

    回归背景：只按 `still_hot → seal_time` 排时，一只**今天已断板**的票（同样 09:25 封板）
    会排到"今天 3 连板"的前面 —— 对短线选手是错的信号（在板的才是可接力的）。
    """
    dates = [date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)]
    facts = [
        # 断板：11-05 无板（prev_is_lu 为真 = 昨日涨停今日断板）
        {
            "trade_date": dates[0],
            "symbol": "600001",
            "name": "已断",
            "is_lu": True,
            "is_zb": False,
            "prev_is_lu": False,
            "streak": 1,
            "seal_time": "09:25:00",
            "seal_fund": None,
            "break_count": None,
            "circ_mv": None,
        },
        # 11-04 断板（昨日涨停今日断板）：与首板日相邻 → 同一轮 episode
        {
            "trade_date": dates[1],
            "symbol": "600001",
            "name": "已断",
            "is_lu": False,
            "is_zb": False,
            "prev_is_lu": True,
            "streak": 0,
            "seal_time": None,
            "seal_fund": None,
            "break_count": None,
            "circ_mv": None,
        },
        # 今日 3 连板，但封板较晚
        {
            "trade_date": dates[2],
            "symbol": "600002",
            "name": "在板",
            "is_lu": True,
            "is_zb": False,
            "prev_is_lu": True,
            "streak": 3,
            "seal_time": "14:30:00",
            "seal_fund": None,
            "break_count": None,
            "circ_mv": None,
        },
    ]
    episodes = build_episodes(facts, dates)
    ordered = sort_episodes(episodes, "hot")
    assert [e.symbol for e in ordered] == ["600002", "600001"]
    assert [e.stage for e in ordered] == ["board", "dropped"]
