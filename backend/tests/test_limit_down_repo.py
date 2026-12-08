"""`limit_down_repo` 的纯逻辑单测（**不连库**）。

只覆盖不依赖 SQL 执行的部分：批内去重、分批切块、短路/校验行为，以及模型元数据契约。
凡是必须真库才能验证的（`ON CONFLICT` 的 `WHERE fact_source='backfill'` 守卫、SQL 计划、
排序结果）这里**不做假测试**——夹具是"一调就炸"的 stub，用来证明"这条路根本没碰库"，
而不是用来冒充数据库。真库断言留给 e2e / 回补对拍。
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import UniqueConstraint

from app.models.limit_down import MarketLimitDownStockDaily
from app.repositories import limit_down_repo as repo


class _ExplodingSession:
    """一被访问就失败的 session stub：负责证明短路口没有落库。"""

    async def execute(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("短路路径不应执行 SQL")

    async def flush(self) -> None:
        raise AssertionError("短路路径不应 flush")


def _row(trade_date: date, stock_id: int, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "trade_date": trade_date,
        "stock_id": stock_id,
        "symbol": f"{stock_id:06d}.SZ",
        "is_dt": True,
        "touched_down": True,
        "is_open": False,
        "prev_is_dt": False,
        "streak": 1,
        "fact_source": "local_calc",
    }
    row.update(overrides)
    return row


D1 = date(2026, 10, 9)
D2 = date(2026, 10, 10)


# ----- 常量契约 ---------------------------------------------------------------


def test_backfill_source_literal() -> None:
    # 回补脚本与 upsert 守卫共用的字面量，漂移即静默退化成"回补能改实时行"
    assert repo.BACKFILL_SOURCE == "backfill"


def test_upsert_chunk_positive_and_below_bind_limit() -> None:
    assert repo._UPSERT_CHUNK == 1000
    # 10 列/行 × 1000 = 10000 绑定参数，远低于 asyncpg 单语句 32767
    assert repo._UPSERT_CHUNK * 10 < 32767


# ----- _dedupe_rows -----------------------------------------------------------


def test_dedupe_empty() -> None:
    assert repo._dedupe_rows([]) == []


def test_dedupe_keeps_last_occurrence_per_key() -> None:
    rows = [
        _row(D1, 1, streak=1),
        _row(D1, 1, streak=7, symbol="000001.SZ"),
        _row(D1, 2, streak=2),
    ]
    deduped = repo._dedupe_rows(rows)
    assert len(deduped) == 2
    by_key = {(r["trade_date"], r["stock_id"]): r for r in deduped}
    assert by_key[(D1, 1)]["streak"] == 7  # 后者胜
    assert by_key[(D1, 2)]["streak"] == 2


def test_dedupe_key_includes_trade_date() -> None:
    # 只按 stock_id 去重会静默丢掉另一天的行
    rows = [_row(D1, 1), _row(D2, 1)]
    assert len(repo._dedupe_rows(rows)) == 2


def test_dedupe_backfill_only_drops_non_backfill_rows() -> None:
    rows = [
        _row(D1, 1, fact_source="local_calc"),
        _row(D1, 2, fact_source="backfill"),
    ]
    deduped = repo._dedupe_rows(rows, backfill_only=True)
    assert [r["stock_id"] for r in deduped] == [2]


def test_dedupe_backfill_only_allows_missing_source_key_to_be_dropped() -> None:
    row = _row(D1, 1)
    row.pop("fact_source")
    assert repo._dedupe_rows([row], backfill_only=True) == []


def test_dedupe_without_backfill_only_keeps_all_sources() -> None:
    rows = [
        _row(D1, 1, fact_source="local_calc"),
        _row(D1, 2, fact_source="backfill"),
    ]
    assert len(repo._dedupe_rows(rows)) == 2


# ----- _chunks ----------------------------------------------------------------


def test_chunks_empty() -> None:
    assert repo._chunks([], 1000) == []


def test_chunks_sizes() -> None:
    rows = [_row(D1, i) for i in range(2500)]
    batches = repo._chunks(rows, 1000)
    assert [len(b) for b in batches] == [1000, 1000, 500]
    # 切块不丢行也不改顺序
    assert [r["stock_id"] for r in batches[0] + batches[1] + batches[2]] == list(range(2500))


def test_chunks_exact_multiple_has_no_empty_tail() -> None:
    assert [len(b) for b in repo._chunks([_row(D1, i) for i in range(2000)], 1000)] == [1000, 1000]


def test_chunks_rejects_non_positive_size() -> None:
    with pytest.raises(ValueError):
        repo._chunks([_row(D1, 1)], 0)


# ----- 短路 / 空输入：不碰库 --------------------------------------------------


async def test_upsert_empty_rows_returns_zero_without_db() -> None:
    assert await repo.upsert_limit_down_stock_daily(_ExplodingSession(), []) == 0  # type: ignore[arg-type]


async def test_upsert_backfill_only_all_filtered_returns_zero_without_db() -> None:
    rows = [_row(D1, 1, fact_source="local_calc")]
    assert (
        await repo.upsert_limit_down_stock_daily(_ExplodingSession(), rows, backfill_only=True)  # type: ignore[arg-type]
        == 0
    )


async def test_facts_in_range_start_after_end_returns_empty_without_db() -> None:
    assert (
        await repo.list_limit_down_stock_facts_in_range(_ExplodingSession(), D2, D1)  # type: ignore[arg-type]
        == []
    )


async def test_missing_dates_empty_input_returns_empty_without_db() -> None:
    assert await repo.limit_down_stock_daily_missing_dates(_ExplodingSession(), []) == []  # type: ignore[arg-type]


async def test_recent_trade_dates_non_positive_limit_returns_empty_without_db() -> None:
    assert await repo.list_recent_trade_dates(_ExplodingSession(), D1, 0) == []  # type: ignore[arg-type]
    assert await repo.list_recent_trade_dates(_ExplodingSession(), D1, -5) == []  # type: ignore[arg-type]


# ----- 模型元数据契约 ---------------------------------------------------------


def test_model_table_and_unique_constraint() -> None:
    table = MarketLimitDownStockDaily.__table__
    assert table.name == "market_limit_down_stock_daily"
    unique = [
        c
        for c in table.constraints
        if isinstance(c, UniqueConstraint) and c.name == "uq_limit_down_stock_daily_date_stock"
    ]
    assert len(unique) == 1
    assert [col.name for col in unique[0].columns] == ["trade_date", "stock_id"]


def test_model_columns_are_not_nullable() -> None:
    table = MarketLimitDownStockDaily.__table__
    expected = {
        "id",
        "trade_date",
        "stock_id",
        "symbol",
        "is_dt",
        "touched_down",
        "is_open",
        "prev_is_dt",
        "streak",
        "fact_source",
    }
    assert set(table.columns.keys()) == expected
    for name in expected - {"id"}:
        assert table.columns[name].nullable is False, name


def test_model_defaults() -> None:
    table = MarketLimitDownStockDaily.__table__
    assert table.columns["streak"].default.arg == 0
    assert table.columns["fact_source"].default.arg == "local_calc"
    assert table.columns["id"].primary_key is True
