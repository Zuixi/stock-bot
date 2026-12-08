"""跌停事实行构造 `build_down_fact_rows` 的纯函数单测（无 DB、无网络）。

覆盖脚本/回补最怕静默错的四件事：价格容差、跌停打开、断跌入选、streak 截断。
`backfill_limit_down.py` 的 docstring 引用的测试就是本文件。
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.services.limit_down_facts import LOOKBACK_DAYS, build_down_fact_rows

D1 = date(2026, 11, 2)
D2 = date(2026, 11, 3)
D3 = date(2026, 11, 4)
DATES = [D1, D2, D3]


def _row(
    stock_id: int,
    trade_date: date,
    *,
    close: float | None,
    low: float | None,
    down_limit: float | None,
    symbol: str = "600000",
) -> dict[str, Any]:
    return {
        "stock_id": stock_id,
        "trade_date": trade_date,
        "symbol": symbol,
        "close": close,
        "low": low,
        "down_limit": down_limit,
    }


def _by_symbol(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {row["symbol"]: row for row in rows}


def test_close_within_half_cent_tolerance_is_limit_down() -> None:
    """`close <= down_limit + 0.005` 算跌停（与情绪 breadth 的 dt_count 逐字一致）。"""
    rows = build_down_fact_rows([_row(1, D3, close=9.005, low=9.0, down_limit=9.0)], DATES, D3)

    assert rows == [
        {
            "trade_date": D3,
            "stock_id": 1,
            "symbol": "600000",
            "is_dt": True,
            "touched_down": True,
            "is_open": False,
            "prev_is_dt": False,
            "streak": 1,
        }
    ]


def test_touched_but_closed_above_limit_is_open_not_dt() -> None:
    """触及跌停但收盘拉回：`is_open=True`、`is_dt=False`，仍入事实表。"""
    rows = build_down_fact_rows([_row(1, D3, close=9.02, low=9.0, down_limit=9.0)], DATES, D3)

    item = rows[0]
    assert item["is_dt"] is False
    assert item["touched_down"] is True
    assert item["is_open"] is True
    assert item["streak"] == 0


def test_prev_limit_down_but_today_not_is_included_as_dropped() -> None:
    """昨天跌停、今天没跌停 → `prev_is_dt=True` 的"断跌"行必须入表。"""
    rows = build_down_fact_rows(
        [
            _row(1, D2, close=9.0, low=9.0, down_limit=9.0),
            _row(1, D3, close=9.5, low=9.4, down_limit=9.0),
        ],
        DATES,
        D3,
    )

    item = rows[0]
    assert item["is_dt"] is False
    assert item["touched_down"] is False
    assert item["prev_is_dt"] is True
    assert item["streak"] == 0


def test_streak_counts_consecutive_limit_days_and_stops_at_non_limit() -> None:
    """streak 沿该股自己的行情日回看，遇非跌停即停（停牌日不截断）。"""
    rows = build_down_fact_rows(
        [
            _row(1, D1, close=9.0, low=9.0, down_limit=9.0, symbol="600001"),
            _row(1, D2, close=8.1, low=8.1, down_limit=8.1, symbol="600001"),
            _row(1, D3, close=7.29, low=7.29, down_limit=7.29, symbol="600001"),
            # 中间断了一天：只算今天这一板
            _row(2, D1, close=9.0, low=9.0, down_limit=9.0, symbol="600002"),
            _row(2, D2, close=9.5, low=9.4, down_limit=9.0, symbol="600002"),
            _row(2, D3, close=9.0, low=9.0, down_limit=9.0, symbol="600002"),
        ],
        DATES,
        D3,
    )

    items = _by_symbol(rows)
    assert items["600001"]["streak"] == 3
    assert items["600002"]["streak"] == 1


def test_streak_is_capped_at_lookback_window() -> None:
    """连续跌停超过回看窗口时，streak 报上限（`STREAK_CAPPED_AT`）。"""
    dates = [D1 + timedelta(days=i) for i in range(LOOKBACK_DAYS + 3)]
    rows = build_down_fact_rows(
        [_row(1, d, close=9.0, low=9.0, down_limit=9.0) for d in dates],
        dates,
        dates[-1],
    )

    assert rows[0]["streak"] == LOOKBACK_DAYS


def test_rows_without_limit_price_or_close_are_skipped() -> None:
    """缺限价/收盘价的日子不进窗口（既算不出 is_dt，也不能断言没跌停）。"""
    rows = build_down_fact_rows(
        [
            _row(1, D3, close=9.0, low=9.0, down_limit=None),
            _row(2, D3, close=None, low=9.0, down_limit=9.0),
        ],
        DATES,
        D3,
    )

    assert rows == []


def test_stock_without_as_of_bar_is_excluded() -> None:
    """当日没有行情的票不产出事实行（哪怕昨天跌停）。"""
    rows = build_down_fact_rows([_row(1, D2, close=9.0, low=9.0, down_limit=9.0)], DATES, D3)

    assert rows == []
