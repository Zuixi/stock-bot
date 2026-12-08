"""跌停事实的行构造（P5）：与涨停方向**对称**的判定，但复用同一套 episode 引擎。

口径（与 `market_limit_up_stock_daily` 镜像）：

- `is_dt` = `close <= down_limit + 0.005`（收盘跌停，0.005 是价格档位的半分容差，
  与 `limit_up_repo._BREADTH_SQL` 的 `dt_count` **逐字一致**——两处口径漂移会让
  跌停事实表与 `market_sentiment_daily.dt_count` 对不上）。
- `touched_down` = `low <= down_limit + 0.005`（盘中触及跌停）
- `is_open` = `touched_down and not is_dt`（**跌停打开**，对应涨停方向的 `is_zb`）
- `prev_is_dt` = 该股在**上一个交易日**是否收跌停（当日无行情 → False，与"没有事实行"同义）
- `streak` = 截至当日的**连续跌停**数：沿该股**自己有行情的交易日**回看，遇第一个非跌停即停。
  停牌日不计数也不截断（对齐涨停方向的 policy A：gaps-and-islands 只在该股实际有行的日子上分段）。

行集 = `is_dt ∪ is_open ∪ prev_is_dt`（与涨停方向"候选窗口 ∪ 炸板"同构）：既包含今天跌停的、
今天跌停打开的，也包含昨天跌停今天没跌停的票（断跌），这样"生命周期的最后一格"永远是事实。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

#: 连跌回看窗口（交易日）。12 个连续跌停已属极端（A 股历史罕见），再长没有信息量；
#: 命中窗口边界时 `streak` 记为该窗口内的计数并标 `STREAK_CAPPED_AT`（见下）。
LOOKBACK_DAYS = 12

#: `streak` 在窗口边界处被截断时的上限（外层可用它判断"至少 N 连跌"）。
STREAK_CAPPED_AT = LOOKBACK_DAYS

#: 价格容差：与 `_BREADTH_SQL` 的 `down_limit + 0.005` 保持一致。
_PRICE_EPS = 0.005


async def fetch_down_window(db: AsyncSession, start: date, end: date) -> list[dict[str, Any]]:
    """`[start, end]` 内逐股逐日的收盘/最低/跌停价（供纯函数计算事实行）。

    只回判定需要的 6 列；`JOIN stock_price_limits` 是**内连接**：缺限价的交易日不进窗口
    （缺限价的日子里既算不出 `is_dt` 也无法断言"没跌停"）。
    """
    if start > end:
        return []
    sql = text(
        """
        SELECT q.stock_id,
               q.trade_date,
               s.symbol,
               q.close,
               q.low,
               l.down_limit
        FROM daily_quotes q
        JOIN stock_price_limits l
          ON l.stock_id = q.stock_id AND l.trade_date = q.trade_date
        LEFT JOIN stocks s ON s.id = q.stock_id
        WHERE q.trade_date >= :start AND q.trade_date <= :end
        """
    )
    rows = (await db.execute(sql, {"start": start, "end": end})).mappings().all()
    return [dict(r) for r in rows]


def build_down_fact_rows(
    window_rows: list[dict[str, Any]], dates: list[date], as_of: date
) -> list[dict[str, Any]]:
    """一个窗口的行情 → `as_of` 当日的跌停事实行（纯函数，可单测）。

    `dates` 是**升序的真实交易日**（含 `as_of` 与回看窗口）；$window_rows$ 可超出 `dates`
    的范围（调用方只按需裁剪）。返回行字段：`trade_date, stock_id, symbol, is_dt,
    touched_down, is_open, prev_is_dt, streak`。
    """
    if not dates or as_of not in dates:
        return []
    idx = {d: i for i, d in enumerate(dates)}
    as_of_i = idx[as_of]
    prev_date = dates[as_of_i - 1] if as_of_i > 0 else None

    # (stock_id, date) → 该日的跌停判定
    is_dt: dict[tuple[int, date], bool] = {}
    is_open: dict[tuple[int, date], bool] = {}
    symbol_of: dict[int, str] = {}
    days_by_stock: dict[int, list[date]] = {}

    for row in window_rows:
        d = row["trade_date"]
        if d not in idx or idx[d] > as_of_i:
            continue
        stock_id = int(row["stock_id"])
        close = row["close"]
        low = row["low"]
        down_limit = row["down_limit"]
        if down_limit is None or close is None:
            continue
        symbol_of.setdefault(stock_id, str(row["symbol"] or ""))
        closed_at_limit = float(close) <= float(down_limit) + _PRICE_EPS
        touched = low is not None and float(low) <= float(down_limit) + _PRICE_EPS
        is_dt[(stock_id, d)] = closed_at_limit
        is_open[(stock_id, d)] = touched and not closed_at_limit
        days_by_stock.setdefault(stock_id, []).append(d)

    out: list[dict[str, Any]] = []
    for stock_id, days in days_by_stock.items():
        if as_of not in days:
            continue
        is_dt_today = is_dt[(stock_id, as_of)]
        is_open_today = is_open[(stock_id, as_of)]
        prev_is_dt = bool(is_dt.get((stock_id, prev_date), False)) if prev_date else False
        if not (is_dt_today or is_open_today or prev_is_dt):
            continue
        out.append(
            {
                "trade_date": as_of,
                "stock_id": stock_id,
                "symbol": symbol_of.get(stock_id, ""),
                "is_dt": is_dt_today,
                "touched_down": is_dt_today or is_open_today,
                "is_open": is_open_today,
                "prev_is_dt": prev_is_dt,
                "streak": _count_streak(days, is_dt, stock_id, as_of),
            }
        )
    out.sort(key=lambda r: r["symbol"])
    return out


def _count_streak(
    days: list[date], is_dt: dict[tuple[int, date], bool], stock_id: int, as_of: date
) -> int:
    """截至 `as_of` 的连续跌停数（沿该股自己的行情日回看，非跌停即停）。"""
    own_days = sorted(d for d in days if d <= as_of)
    streak = 0
    for d in reversed(own_days):
        if not is_dt.get((stock_id, d), False):
            break
        streak += 1
        if streak >= STREAK_CAPPED_AT:
            break
    return streak
