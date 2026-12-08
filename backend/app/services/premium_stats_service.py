"""涨停次日溢价前瞻统计：封板时间 × 连板高度的纯聚合 + Redis 读穿缓存。

口径（数据全部来自 `limit_up_repo.list_limit_up_fact_outcomes`，本模块**只聚合**，
不重算涨停、不插值）：

1. **缺失 ≠ 0**。当日收盘或次日开盘/收盘任一缺失的行直接跳过，不填 0——"无法观测"
   不是"0% 溢价"。
2. **网格是完整的 5×4 = 20 格**（`SEAL_BUCKETS` × `BOARD_BUCKETS` 顺序固定），
   零样本格也照样返回，只是指标为 `None` 且 `low_sample=True`。前端因此不用自己补格。
3. **小样本要说出来**。`n < low_sample_n`（默认 20）或 `n == 0` 时 `low_sample=True`；
   比率/均值一律 `round(..., 4)`。
4. **缓存值必须 JSON 安全**：`as_of` / `window.start` / `window.end` 以 `isoformat()`
   字符串返回，报价 `Decimal` 全部转 `float`；缓存客户端按 JSON 反序列化读出，
   任何 `date`/`Decimal` 残留都会在写缓存时炸掉。

窗口：`as_of` 取事实表最近交易日；`dates` 取 `as_of` 往前 `days + 1` 个交易日
（+1 天是为了让窗口最后一天也有"次日"可观测，否则最后一天的行永远算不出溢价）。
缓存键 `v2:(days, as_of)`，TTL 600s（v2 = 复权价/缺次日事实口径修正后换键）：这是统计面板读，
不进热路径。
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import limit_up_repo

DEFAULT_DAYS = 120
MIN_DAYS, MAX_DAYS = 30, 250
LOW_SAMPLE_N = 20
CACHE_TTL = 600

#: 封板时间桶（`seal_time` 为 `HH:MM:SS`，字符串比较即可）与展示标签。
SEAL_BUCKETS = (
    ("early", "早盘(≤10:00)"),
    ("morning", "上午(≤11:30)"),
    ("afternoon", "午后(≤14:00)"),
    ("late", "尾盘(>14:00)"),
    ("unknown", "未知"),
)

#: 连板高度桶（`streak` 为当日收盘连板数）。
BOARD_BUCKETS = (("b1", "1板"), ("b2", "2板"), ("b3", "3板"), ("b4", "≥4板"))


def bucket_seal(seal_time: str | None) -> str:
    """封板时间 → 时间桶 key。空值 → `unknown`（缺失 ≠ 早盘）。"""
    if not seal_time:
        return "unknown"
    if seal_time <= "10:00:00":
        return "early"
    if seal_time <= "11:30:00":
        return "morning"
    if seal_time <= "14:00:00":
        return "afternoon"
    return "late"


def bucket_board(streak: int) -> str:
    """连板数 → 高度桶 key（≥4 全部归 `b4`）。"""
    if streak <= 1:
        return "b1"
    if streak == 2:
        return "b2"
    if streak == 3:
        return "b3"
    return "b4"


def _aggregate(rows: list[tuple[float, float, bool | None]], low_sample_n: int) -> dict[str, Any]:
    """一组样本 → 聚合指标。空组：指标 `None`、`low_sample=True`。

    `promotion_rate` 的分母只算**次日事实可观测**的样本（第三项非 None）：次日整日
    缺事实时"无行"不等于"没涨停"，不能伪造 False 拉低晋级率。
    """
    n = len(rows)
    if n == 0:
        return {
            "n": 0,
            "open_win_rate": None,
            "avg_open_premium": None,
            "avg_next_pct": None,
            "promotion_rate": None,
            "low_sample": True,
        }
    promotion_rows = [r for r in rows if r[2] is not None]
    return {
        "n": n,
        "open_win_rate": round(sum(1 for r in rows if r[0] > 0) / n, 4),
        "avg_open_premium": round(sum(r[0] for r in rows) / n, 4),
        "avg_next_pct": round(sum(r[1] for r in rows) / n, 4),
        "promotion_rate": (
            round(sum(1 for r in promotion_rows if r[2]) / len(promotion_rows), 4)
            if promotion_rows
            else None
        ),
        # n == 0 已在上面返回 True；非零样本用阈值（low_sample_n=0 时也保持"n==0 → True"）。
        "low_sample": n < low_sample_n,
    }


def build_premium_stats(
    outcomes: list[dict[str, Any]], *, low_sample_n: int = LOW_SAMPLE_N
) -> dict[str, Any]:
    """涨停事实行 → `overall` + 完整 5×4 网格的溢价统计。

    每行：`open_premium = (next_open - close_d) / close_d`、
    `next_pct = (next_close - close_d) / close_d`；`close_d` 缺失/为 0 或次日
    开盘/收盘缺失的行跳过（缺失 ≠ 0）。

    `next_is_lu` 为 `None` = 次日事实整日缺失、晋级状态**不可观测**：该行仍计入
    溢价/涨幅（价格可观测），但不进 `promotion_rate` 的分母。
    """
    overall_rows: list[tuple[float, float, bool | None]] = []
    cell_rows: dict[tuple[str, str], list[tuple[float, float, bool | None]]] = {
        (seal, board): [] for seal, _ in SEAL_BUCKETS for board, _ in BOARD_BUCKETS
    }

    for row in outcomes:
        close_d = row.get("close_d")
        next_open = row.get("next_open")
        next_close = row.get("next_close")
        if close_d is None or next_open is None or next_close is None:
            continue
        if close_d == 0:
            continue
        close_f = float(close_d)
        open_f = float(next_open)
        next_f = float(next_close)
        next_is_lu = row.get("next_is_lu")
        values = (
            (open_f - close_f) / close_f,
            (next_f - close_f) / close_f,
            None if next_is_lu is None else bool(next_is_lu),
        )
        overall_rows.append(values)
        key = (
            bucket_seal(row.get("seal_time")),
            bucket_board(int(row.get("streak") or 0)),
        )
        cell_rows[key].append(values)

    cells = [
        {
            "seal_bucket": seal,
            "board_bucket": board,
            **_aggregate(cell_rows[(seal, board)], low_sample_n),
        }
        for seal, _ in SEAL_BUCKETS
        for board, _ in BOARD_BUCKETS
    ]

    return {
        "seal_buckets": [{"key": key, "label": label} for key, label in SEAL_BUCKETS],
        "board_buckets": [{"key": key, "label": label} for key, label in BOARD_BUCKETS],
        "overall": _aggregate(overall_rows, low_sample_n),
        "cells": cells,
        "samples": len(overall_rows),
    }


async def get_premium_stats(
    db: AsyncSession, cache: Any | None, *, days: int = DEFAULT_DAYS
) -> dict[str, Any]:
    """`GET /market/limit-up/premium-stats` 的服务装配（缓存读穿 + 事实表窗口）。

    `days` 越界直接 `ValueError`（路由层转 422），不静默夹取：夹取会让调用方以为
    自己拿到了请求的窗口。`cache` 允许 `None`（纯函数级测试）。
    """
    if days < MIN_DAYS or days > MAX_DAYS:
        raise ValueError(f"days must be within [{MIN_DAYS}, {MAX_DAYS}], got {days}")

    as_of = await limit_up_repo.latest_limit_up_stock_date(db)
    if as_of is None:
        built = build_premium_stats([])
        return {
            "as_of": None,
            "window": {"days": days, "start": None, "end": None, "samples": 0},
            "seal_buckets": built["seal_buckets"],
            "board_buckets": built["board_buckets"],
            "overall": built["overall"],
            "cells": built["cells"],
            "samples": 0,
            "degraded_reason": "no_fact_rows",
        }

    # v2：口径修正（复权价 + 缺次日事实不再伪造 False）后换键，避免部署后 600s 内
    # 继续吐旧语义的缓存。
    cache_key = f"market:limit-up:premium:v2:{days}:{as_of.isoformat()}"
    if cache is not None:
        cached = await cache.get(cache_key)
        # 命中即返回整份 payload（键里已含 days 与 as_of，窗口不会漂移）。
        if isinstance(cached, dict):
            return cached

    # +1：窗口最后一天也要有"次日"才能算溢价。
    dates = await limit_up_repo.list_recent_trade_dates(db, as_of, days + 1)
    missing_dates = set(await limit_up_repo.limit_up_stock_daily_missing_dates(db, dates))
    outcomes = await limit_up_repo.list_limit_up_fact_outcomes(db, dates)
    # `list_limit_up_fact_outcomes` 的 `next_is_lu` 是 LEFT JOIN 的 `nf.is_lu`，SQL NULL
    # 有两种含义，必须在此归一化：
    #   - 次日**整日**没入库 → 不可观测（None），不进 promotion_rate 分母；
    #   - 次日已入库、只是该股没涨停 → False（事实表行集包含所有涨停股，"无行"=没涨停）。
    # 若把后者也当 None，晋级率就只剩"次日又涨停"的样本 → 恒 100%。
    outcomes = [
        {
            **row,
            "next_is_lu": (None if row["next_date"] in missing_dates else bool(row["next_is_lu"])),
        }
        for row in outcomes
    ]

    built = build_premium_stats(outcomes)
    # 窗口自描述必须报**被采样的**那 days 天：`dates` 多取的末项只用于给倒数第二天
    # 提供"次日"，把它算进 samples 会让前端读成"实际 121 日 > 请求 120 日"。
    sample_dates = dates[:-1] if len(dates) > 1 else dates
    payload: dict[str, Any] = {
        # date 一律 isoformat：缓存/HTTP 边界只能吃 JSON 值。
        "as_of": as_of.isoformat(),
        "window": {
            "days": days,
            "start": sample_dates[0].isoformat() if sample_dates else None,
            "end": sample_dates[-1].isoformat() if sample_dates else None,
            "samples": len(sample_dates),
        },
        **built,
        # 窗口缺事实优先报 facts_gap（晋级率按可观测子集算，但整体样本仍不完整）；
        # 全无样本再报 no_samples。
        "degraded_reason": (
            "facts_gap" if missing_dates else ("no_samples" if built["samples"] == 0 else None)
        ),
    }

    if cache is not None:
        await cache.set(cache_key, payload, ttl=CACHE_TTL)
    return payload
