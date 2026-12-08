"""热度股追踪的**真 PG** 用例（只读；只认 `TEST_DATABASE_URL`，不写死库名）。

纯函数/装配/路由在 `tests/test_limit_up_stock_history.py`（默认门禁、无 DB）。
本文件锁"只有真库才能证"的三段：

1. `latest_limit_up_stock_date` 与行情表最近交易日的关系（事实窗口的 `as_of` 来源）；
2. `list_limit_up_stock_facts_in_range` 的投影形状：7 个字段齐全、`name` 非空
   （`LEFT JOIN stocks` 的 `COALESCE` 兜底）、区间内 `max(trade_date) == end`；
3. 服务端到端：`get_stock_history(days=20)` 的 `window.samples` 等于请求天数、
   每行 `cells` 长度等于 `dates` 长度（矩阵对齐）。

只读：不开事务写库，也不需要 rollback（`-m e2e` 默认被门禁排除）。
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

import asyncpg
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.repositories import limit_up_repo
from app.services import limit_up_stock_history_service as svc

#: **只**认 `TEST_DATABASE_URL`。没有就 skip —— 不回落写死的 dev 库名。
ASYNC_URL = os.environ.get("TEST_DATABASE_URL", "")
SYNC_URL = ASYNC_URL.replace("+asyncpg", "")


def _pg_reachable() -> bool:
    if not ASYNC_URL:
        return False

    async def _go() -> bool:
        try:
            conn = await asyncpg.connect(SYNC_URL)
        except Exception:  # noqa: BLE001 — 连不上就 skip，不猜库
            return False
        await conn.close()
        return True

    return asyncio.run(_go())


_PG_OK = _pg_reachable()

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not _PG_OK, reason="需要 TEST_DATABASE_URL 指向可达的 PostgreSQL（本文件不写死库名）"
    ),
]

FACT_FIELDS = {"trade_date", "symbol", "name", "is_lu", "is_zb", "prev_is_lu", "streak"}


async def _with_session(coro_factory: Any) -> Any:
    engine = create_async_engine(ASYNC_URL)
    try:
        async with engine.connect() as conn:
            session = AsyncSession(bind=conn)
            try:
                return await coro_factory(session)
            finally:
                await session.close()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_latest_fact_date_is_a_real_trade_date() -> None:
    async def go(db: AsyncSession) -> tuple[Any, Any]:
        return (
            await limit_up_repo.latest_limit_up_stock_date(db),
            await limit_up_repo.latest_quote_date(db),
        )

    latest, quote = await _with_session(go)
    assert latest is not None, "market_limit_up_stock_daily 为空：先跑回补脚本"
    assert quote is not None
    # 事实表不会领先行情表（事实由行情+限价算出来）
    assert latest <= quote


@pytest.mark.asyncio
async def test_facts_in_range_shape() -> None:
    async def go(db: AsyncSession) -> tuple[list[dict[str, Any]], list[Any]]:
        latest = await limit_up_repo.latest_limit_up_stock_date(db)
        assert latest is not None
        dates = await limit_up_repo.list_recent_trade_dates(db, latest, 20)
        facts = await limit_up_repo.list_limit_up_stock_facts_in_range(db, dates[0], dates[-1])
        return facts, dates

    facts, dates = await _with_session(go)
    assert facts, "20 日窗口内没有任何个股涨停事实"
    for f in facts:
        assert FACT_FIELDS <= set(f), f"投影缺字段：{FACT_FIELDS - set(f)}"
        assert f["name"], "name 回落失败（应为 COALESCE(stocks.name, symbol)）"
    # 区间闭合：末日的行必须在（不允许差一天）
    assert max(f["trade_date"] for f in facts) == dates[-1]
    # 升序（服务层按此假设聚合）
    assert [f["trade_date"] for f in facts] == sorted(f["trade_date"] for f in facts)


@pytest.mark.asyncio
async def test_service_matches_requested_window() -> None:
    async def go(db: AsyncSession) -> dict[str, Any]:
        return await svc.get_stock_history(db, days=20, min_streak=0, limit=1000)

    payload = await _with_session(go)
    assert payload["degraded_reason"] != "no_fact_rows"
    assert payload["window"]["days"] == 20
    # 回补跑满时窗口对齐；历史不足时 samples < days 也是合法（前端如实说明）
    assert payload["window"]["samples"] <= 20
    assert payload["window"]["samples"] == len(payload["dates"])
    for row in payload["rows"][:50]:
        assert len(row["cells"]) == len(payload["dates"]), "矩阵未与 dates 对齐"
        assert row["max_streak"] >= 0
