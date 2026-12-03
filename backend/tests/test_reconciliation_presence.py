"""batch 域覆盖以 DB 行数为权威（2026-12 假 stale 回归）。无库用例不触网；真库用例只认
TEST_DATABASE_URL，未设置/不可达时 skip，写入全部回滚。

事故形态：`ingest_batches` 账本对某些域/某些日从来没人封存（或封存被清），但对应表里
**行明明在库里**。若覆盖率只认 `sealed`，这些日子会被永久判成缺口：freshness 报 stale，
且 apply 时每轮只补 1 天（`BATCH_REFETCH_LIMIT`）永远追不上——修法是
`covered = sealed | present`，其中 `present = _present_days(...)` 直接按 DB 行数判存在。

本文件锁四件事（都不改生产代码）：

1. `_present_days` **fail-open**：读不到就视为"未入库"，并清理会话（宁可多拉，不可漏补）。
2. 未知域名 / 空日期集**不发 SQL**（不能为了"顺手查一下"去打全表）。
3. 语句真的打到**该域的表与业务日期列**上（独立字面量表，不从 `_BATCH_ROW_MODELS` 反推，
   否则实现写错也一起错）；`share_float` 按 `float_date` 判存在，**不得**用 `ann_date`。
4. 事故重放：行在库、账本为空 ⇒ `ok`；真空域仍 `stale`（不越权"治"真正缺数的域），
   且读路径**不写账本**（不得靠伪造封存来"自愈"）。
"""

from __future__ import annotations

import asyncio
import os
from datetime import date
from typing import Any

import asyncpg
import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.models.data_quality import IngestBatch
from app.models.index_daily import IndexDaily
from app.models.market_data import NorthboundDaily, ShareFloat
from app.services import reconciliation_service as rc

#: 合成日（远离真实数据；真库用例的写入全部回滚）。
DAYS = [date(2019, 1, 7), date(2019, 1, 8), date(2019, 1, 9)]

#: **独立**字面量表：域 → (表名, 业务日期列)。刻意不从 `rc._BATCH_ROW_MODELS` 推导——
#: 从实现反推的断言等于自己证自己。改这里必须同时改实现，门禁才会红。
PRESENCE_TARGETS: dict[str, tuple[str, str]] = {
    "limit_up_stock_daily": ("market_limit_up_stock_daily", "trade_date"),
    "dragon_tiger": ("dragon_tiger_entries", "trade_date"),
    "block_trade": ("block_trades", "trade_date"),
    "share_float": ("share_floats", "float_date"),
    "repurchase": ("stock_repurchases", "ann_date"),
    "northbound": ("northbound_daily", "trade_date"),
    "market_moneyflow": ("market_moneyflow_daily", "trade_date"),
    "global_index": ("index_dailies", "trade_date"),
}

#: **只**认 `TEST_DATABASE_URL`，绝不回落到写死的库名。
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

requires_pg = pytest.mark.skipif(
    not _PG_OK, reason="需要 TEST_DATABASE_URL 指向可达的 PostgreSQL（本文件不写死库名）"
)


async def _with_rollback(coro_factory: Any) -> Any:
    """在一个**回滚**的事务里跑：测试不向库里留任何行。"""
    engine = create_async_engine(ASYNC_URL)
    try:
        async with engine.connect() as conn:
            trans = await conn.begin()
            session = AsyncSession(bind=conn)
            try:
                result = await coro_factory(session)
                await session.flush()
                return result
            finally:
                await session.close()
                await trans.rollback()
    finally:
        await engine.dispose()


# ------------------------------------------------------------------ 无库用例


class _ExplodingDB:
    """任何 SQL 都是事故：用来证"这条路径不该发查询"以及 fail-open 行为。"""

    def __init__(self, exc: type[Exception] = RuntimeError) -> None:
        self.exc = exc
        self.rollbacks = 0
        self.calls: list[Any] = []

    async def execute(self, stmt: Any) -> Any:
        self.calls.append(stmt)
        raise self.exc("db down")

    async def rollback(self) -> None:
        self.rollbacks += 1


class _CapturingDB:
    """抓取语句；返回空结果集（`scalars()` 必须同步可迭代，实现就是这么用的）。"""

    def __init__(self) -> None:
        self.stmts: list[Any] = []

    async def execute(self, stmt: Any) -> _CapturingDB:
        self.stmts.append(stmt)
        return self

    def scalars(self) -> list[Any]:
        return []

    async def rollback(self) -> None:  # pragma: no cover — 成功路径不该回滚
        raise AssertionError("成功查询后不得 rollback")


async def test_present_days_lookup_failure_is_fail_open() -> None:
    """读不到 ⇒ 视为"未入库"（宁可多拉，不可漏补），且会话被清理一次。"""
    db = _ExplodingDB(RuntimeError)
    assert await rc._present_days(db, "northbound", DAYS) == set()
    assert db.rollbacks == 1


async def test_present_days_skips_query_for_unknown_domain_and_empty_days() -> None:
    """未知域名/空日期集 ⇒ 不查库。

    额外断言 `calls == []`：`_ExplodingDB` 抛的 `AssertionError` 本身也会被 fail-open
    的 `except Exception` 吞掉，只断言返回值的话这个用例是空转的。
    """
    db = _ExplodingDB(AssertionError)
    assert await rc._present_days(db, "sentiment", DAYS) == set()
    assert await rc._present_days(db, "northbound", []) == set()
    assert db.calls == []
    assert db.rollbacks == 0


@pytest.mark.parametrize(
    ("domain", "table", "column"),
    [(domain, table, column) for domain, (table, column) in PRESENCE_TARGETS.items()],
)
async def test_present_days_statement_targets_domain_table_and_date_column(
    domain: str, table: str, column: str
) -> None:
    """语句必须打在**该域的表与业务日期列**上（域→表分派写错就查错表）。"""
    db = _CapturingDB()
    assert await rc._present_days(db, domain, DAYS) == set()
    assert len(db.stmts) == 1

    sql = str(
        db.stmts[0].compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert f"FROM {table}" in sql, f"{domain} 的语句没有查 {table}：{sql}"
    assert f"{table}.{column}" in sql, f"{domain} 的语句没有按 {table}.{column} 过滤：{sql}"


async def test_share_float_presence_keys_on_float_date_not_ann_date() -> None:
    """`share_floats` 的业务日期是解禁日 `float_date`；`ann_date` 可空且是公告日。"""
    db = _CapturingDB()
    await rc._present_days(db, "share_float", DAYS)
    sql = str(
        db.stmts[0].compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "share_floats.ann_date" not in sql, f"解禁覆盖不得按公告日判：{sql}"


# ------------------------------------------------------------------ 真库用例


@requires_pg
async def test_present_days_reads_float_date_not_ann_date() -> None:
    """行按 `ann_date` 命中但 `float_date` 不命中 ⇒ 该日**不算**已覆盖。"""

    async def _scenario(session: AsyncSession) -> tuple[set[date], set[date]]:
        session.add(ShareFloat(ann_date=DAYS[1], float_date=DAYS[0], ts_code="TST001.SZ"))
        await session.flush()
        by_ann_date = await rc._present_days(session, "share_float", [DAYS[1]])
        by_float_date = await rc._present_days(session, "share_float", [DAYS[0]])
        return by_ann_date, by_float_date

    by_ann_date, by_float_date = await _with_rollback(_scenario)
    assert by_ann_date == set(), "有行是事实，但存在性键是 float_date：ann_date 命中不算覆盖"
    assert by_float_date == {DAYS[0]}


@requires_pg
async def test_freshness_incident_replay_db_rows_without_ledger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """事故重放：期望日全有行、账本为空 ⇒ `ok`（不是 stale），且读路径不写账本。"""

    async def _ledger_count(session: AsyncSession, domain: str) -> int:
        stmt = (
            select(func.count())
            .select_from(IngestBatch)
            .where(IngestBatch.domain == domain, IngestBatch.business_date.in_(DAYS))
        )
        return int((await session.execute(stmt)).scalar() or 0)

    # ── 接缝（签名与生产一致；apply=False 只读巡检，不碰补漏/外呼）────────────
    async def _expected(
        client: Any, *, window_days: int, now: Any = None, cache: Any = None
    ) -> tuple[list[date], bool]:
        return DAYS, False

    async def _universe(db: Any) -> int:
        return 100

    async def _counts(db: Any, domain: str, dates: list[date]) -> dict[date, int]:
        return {d: 0 for d in dates}

    async def _quote_stats(db: Any, day: date) -> tuple[int, float]:
        return 0, 0.0

    async def _day_complete(db: Any, day: date, *, universe: int | None = None) -> bool:
        return False

    monkeypatch.setattr(rc, "expected_trade_dates", _expected)
    monkeypatch.setattr(rc, "_stock_universe_count", _universe)
    monkeypatch.setattr(rc, "_row_counts", _counts)
    monkeypatch.setattr(rc.market_day_service, "quote_day_stats", _quote_stats)
    monkeypatch.setattr(rc.market_day_service, "day_is_complete", _day_complete)

    async def _scenario(session: AsyncSession) -> dict[str, Any]:
        # 1. 清干净合成窗口（2019 年的合成日，真实数据不会在这里）
        await session.execute(delete(IngestBatch).where(IngestBatch.business_date.in_(DAYS)))
        await session.execute(delete(NorthboundDaily).where(NorthboundDaily.trade_date.in_(DAYS)))
        await session.execute(delete(IndexDaily).where(IndexDaily.trade_date.in_(DAYS)))
        await session.flush()
        # 2. 北向：每天一行；全球指数：一行都不给（真空域）
        session.add_all(
            NorthboundDaily(trade_date=d, amount=1.0, amount_kind="turnover") for d in DAYS
        )
        await session.flush()
        assert await _ledger_count(session, "northbound") == 0, "前提：账本必须为空"
        # 3. 只读对账
        result = await rc.reconcile_market_data(
            session, apply=False, only={"northbound", "global_index"}, client=object()
        )
        ledger_after = await _ledger_count(session, "northbound")
        return {"result": result, "ledger_after": ledger_after}

    outcome = await _with_rollback(_scenario)
    domains = outcome["result"]["domains"]

    northbound = domains["northbound"]
    assert northbound["status"] == "ok", "行在库即已覆盖：账本没封存不得报 stale"
    assert northbound["missing_days"] == []
    assert northbound["refetched"] == []  # apply=False 绝不补漏
    assert northbound["latest_in_db"] == DAYS[-1].isoformat()

    global_index = domains["global_index"]
    assert global_index["status"] == "stale", "真空域仍要报缺口——不能靠行数逻辑越权治它"
    assert global_index["missing_days"] == [d.isoformat() for d in DAYS]
    assert global_index["latest_in_db"] is None
    assert global_index["refetched"] == []

    assert outcome["ledger_after"] == 0, "读路径不得写账本（不许靠伪造封存'自愈'）"
