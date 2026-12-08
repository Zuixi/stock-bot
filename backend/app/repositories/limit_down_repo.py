"""跌停个股事实数据访问（`market_limit_down_stock_daily`）。

涨停侧 `limit_up_repo` 的镜像：判定列恒来自交易所限价
（`stock_price_limits.down_limit`），缺失恒 NULL、绝不填 0；回补只能修回补行。
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.limit_down import MarketLimitDownStockDaily
from app.models.quote import DailyQuote
from app.models.stock import Stock

# 回补行标记。**写入方与守卫必须同一个字面量**：回补脚本以它标记新行，upsert 的
# `DO UPDATE ... WHERE <stored> = BACKFILL_SOURCE` 以它识别"可修复的行"。两处各写一份
# 'backfill' 就会静默退化成"回补能改实时行"。
BACKFILL_SOURCE = "backfill"

# 事实表单行 10 列 → asyncpg 单语句 32767 个绑定参数上限下最多约 3200 行；取 1000 留余量
# （跌停行集远小于涨停，分批只为防御"以后有人合并多日再写"）。
_UPSERT_CHUNK = 1000

# upsert 的 DO UPDATE 只覆写**本地判定 + 标识**列：trade_date/stock_id 是冲突键，
# 不参与 set_；fact_source 一并写入，使"回补行仍是回补行"（守卫看的是已存储值，
# 不写它就会留下旧来源标记）。
_FACT_UPDATE_COLUMNS = (
    "symbol",
    "is_dt",
    "touched_down",
    "is_open",
    "prev_is_dt",
    "streak",
    "fact_source",
)


def _dedupe_rows(
    rows: list[dict[str, Any]], *, backfill_only: bool = False
) -> list[dict[str, Any]]:
    """同批内按唯一键 `(trade_date, stock_id)` 去重（pg 的 ON CONFLICT 不处理同批自冲突）。

    去重键必须是完整唯一键——只按 `stock_id` 去重会静默丢掉其他日期的行。
    后出现者胜（调用方按日推进，同日重复行以最后一条为准）。

    `backfill_only=True` 时先**丢弃** `fact_source != BACKFILL_SOURCE` 的行：`ON CONFLICT`
    的守卫只管 `DO UPDATE` 分支，插入分支不受约束 —— 一个写错来源的行会被 INSERT 成
    `local_calc` 行，从此永久免疫回补修复。这里提前剔除，不静默插脏行。
    """
    if backfill_only:
        rows = [r for r in rows if r.get("fact_source") == BACKFILL_SOURCE]
    return list({(r["trade_date"], r["stock_id"]): r for r in rows}.values())


def _chunks(rows: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
    """按 `size` 切批（asyncpg 绑定参数上限的防御；空表回空列表）。"""
    if size <= 0:
        raise ValueError(f"_chunks(size={size}) 必须为正数")
    return [rows[i : i + size] for i in range(0, len(rows), size)]


async def latest_limit_down_stock_date(db: AsyncSession) -> date | None:
    """`market_limit_down_stock_daily` 的最近交易日（事实窗口的 `as_of`，不是"今天"）。"""
    return (
        await db.execute(select(func.max(MarketLimitDownStockDaily.trade_date)))
    ).scalar_one_or_none()


async def list_recent_trade_dates(db: AsyncSession, as_of: date, limit: int) -> list[date]:
    """`as_of` 及之前的最近 `limit` 个交易日（**升序**返回）。

    真源是 `daily_quotes` 实际存在的日期，而不是 trade_cal 推算或 weekday()——库内没有
    持久化交易日历，而"哪些日子真有行情"本身就是最准的可用性判据。
    """
    if limit <= 0:
        return []
    stmt = (
        select(DailyQuote.trade_date)
        .where(DailyQuote.trade_date <= as_of)
        .group_by(DailyQuote.trade_date)
        .order_by(DailyQuote.trade_date.desc())
        .limit(limit)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    return sorted(rows)


async def upsert_limit_down_stock_daily(
    db: AsyncSession, rows: list[dict[str, Any]], *, backfill_only: bool = False
) -> int:
    """幂等写入个股跌停事实；同批内先按唯一键去重。

    `backfill_only=True`：**回补只能修回补行**。`DO UPDATE` 带
    `WHERE market_limit_down_stock_daily.fact_source = 'backfill'`（看**已存储**的列，
    不是 `excluded`），于是当天实时写下的 `local_calc` 行对回补完全不可见；同时传入批里
    `fact_source != 'backfill'` 的行在去重阶段被丢弃（见 :func:`_dedupe_rows`）。
    """
    if not rows:
        return 0
    deduped = _dedupe_rows(rows, backfill_only=backfill_only)
    if not deduped:
        return 0
    total = 0
    for batch in _chunks(deduped, _UPSERT_CHUNK):
        ins = pg_insert(MarketLimitDownStockDaily)
        stmt = ins.values(batch).on_conflict_do_update(
            constraint="uq_limit_down_stock_daily_date_stock",
            set_={c: getattr(ins.excluded, c) for c in _FACT_UPDATE_COLUMNS},
            where=(
                MarketLimitDownStockDaily.fact_source == BACKFILL_SOURCE if backfill_only else None
            ),
        )
        result = cast("CursorResult[Any]", await db.execute(stmt))
        total += int(result.rowcount)
    await db.flush()
    return total


async def list_limit_down_stock_facts_in_range(
    db: AsyncSession, start: date, end: date
) -> list[dict[str, Any]]:
    """`[start, end]` 闭区间内的个股跌停事实（逐日 × 逐股，**升序**）。

    读面专用的**窄投影**：只回矩阵/时间线需要的列，不整行 materialize。
    `name` 用 `COALESCE(stocks.name, symbol)` 且 `stocks` 走 **LEFT** JOIN：事实表是唯一
    真源（`stocks` 缺行只丢名字、不丢事实行）。`is_dt`/`touched_down` 是布尔事实，
    消费方不得把缺失当 false 的替代（缺行 = 未观测）。
    """
    if start > end:
        return []
    stmt = (
        select(
            MarketLimitDownStockDaily.trade_date,
            MarketLimitDownStockDaily.symbol,
            func.coalesce(Stock.name, MarketLimitDownStockDaily.symbol).label("name"),
            MarketLimitDownStockDaily.is_dt,
            MarketLimitDownStockDaily.is_open,
            MarketLimitDownStockDaily.prev_is_dt,
            MarketLimitDownStockDaily.streak,
        )
        .outerjoin(Stock, Stock.id == MarketLimitDownStockDaily.stock_id)
        .where(
            MarketLimitDownStockDaily.trade_date >= start,
            MarketLimitDownStockDaily.trade_date <= end,
        )
        .order_by(MarketLimitDownStockDaily.trade_date, MarketLimitDownStockDaily.symbol)
    )
    rows = (await db.execute(stmt)).mappings().all()
    return [dict(r) for r in rows]


async def list_limit_down_stock_daily(
    db: AsyncSession, as_of: date
) -> list[MarketLimitDownStockDaily]:
    """某交易日的个股跌停事实行（跌停优先、连跌数降序、再按代码升序；排序确定性可测）。"""
    stmt = (
        select(MarketLimitDownStockDaily)
        .where(MarketLimitDownStockDaily.trade_date == as_of)
        .order_by(
            MarketLimitDownStockDaily.is_dt.desc(),
            MarketLimitDownStockDaily.streak.desc(),
            MarketLimitDownStockDaily.symbol,
        )
    )
    return list((await db.execute(stmt)).scalars().all())


async def limit_down_stock_daily_missing_dates(db: AsyncSession, dates: list[date]) -> list[date]:
    """给定交易日中，`market_limit_down_stock_daily` 尚无任何行的那些（回补判据）。"""
    if not dates:
        return []
    present = set(
        (
            await db.execute(
                select(MarketLimitDownStockDaily.trade_date)
                .where(MarketLimitDownStockDaily.trade_date.in_(dates))
                .group_by(MarketLimitDownStockDaily.trade_date)
            )
        )
        .scalars()
        .all()
    )
    return [d for d in dates if d not in present]
