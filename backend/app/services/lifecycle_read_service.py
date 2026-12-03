"""涨停/跌停生命周期读面装配（`direction=up|down` 共用一条代码路径）。

为什么合并：两个方向的读法完全相同（窗口 → 事实 → episode → 过滤/分桶/排序/异动），
差别只有三处——读哪张事实表、字段名映射、`as_of` 取自哪张表。复制一份会让"排序改了
一边、忘了另一边"变成必然。

方向映射（跌停 → episode 引擎的字段名）：

| 跌停列 | 引擎字段 | 含义 |
|---|---|---|
| `is_dt` | `is_lu` | 收盘跌停 |
| `is_open` | `is_zb` | 跌停打开（对应炸板） |
| `prev_is_dt` | `prev_is_lu` | 前一日跌停（对应断板） |

跌停没有东财增强列（封板时间/封单/炸板次数是涨停侧独有的 A 类数据），因此
`seal_time` / `seal_fund` / `circ_mv` 恒为 None —— 前端不显示这几列的空壳，
`hot` 预设自然退化为"阶段名次 → 连板高度"。

纪律（与涨停版逐条一致，见 `plans/lifecycle-architecture.md`）：

1. episode 只在**有事实的交易日**上切分（缺口不能劈开一轮，缺口只报 `facts_gap`）；
2. `total` 是过滤后的总数，`episodes` 才截断到 `limit`；
3. `as_of` 是事实表最近交易日，不是"今天"。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

# 这两个名字**必须**是模块级全局：`_spec()` 在调用期按名字取它们，仓库层测试的标准手法
# 是 `monkeypatch.setattr(生命周期模块, "limit_up_repo", fake)`。删掉"看似未使用"的导入
# 会让那种替换直接 KeyError。
from app.repositories import limit_down_repo, limit_up_repo  # noqa: F401
from app.services import intraday_lifecycle, lifecycle_core, limit_up_service

Direction = Literal["up", "down"]

DEFAULT_DAYS = 45
#: 只开放这些窗口：前端选择器是固定档位，任意值会让"请求的窗口"与"看到的窗口"悄悄不一致。
ALLOWED_DAYS: tuple[int, ...] = (15, 30, 45, 60, 90)

#: 异动窗口：够拆首板/反包、拿到昨日连板数即可，不跟随生命周期 days。
MOVERS_WINDOW_DAYS = 20


def _to_core_facts_up(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return rows


def _to_core_facts_down(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """跌停事实 → episode 引擎字段名（见模块 docstring 的映射表）。"""
    return [
        {
            "trade_date": r["trade_date"],
            "symbol": r["symbol"],
            "name": r["name"],
            "is_lu": r["is_dt"],
            "is_zb": r["is_open"],
            "prev_is_lu": r["prev_is_dt"],
            "streak": r["streak"],
            # 跌停侧没有东财增强列：恒 None（缺失 ≠ 0）
            "seal_time": None,
            "seal_fund": None,
            "break_count": None,
            "circ_mv": None,
        }
        for r in rows
    ]


#: 方向 → (仓库模块, as_of 函数名, 事实读取函数名, 字段映射)。
#: **存函数名而不是函数对象**：`monkeypatch.setattr(repo, "func", fake)` 是仓库层测试的标准
#: 手法，import 期捕获函数引用会让这种替换静默失效（测试红在一个看不出原因的地方）。
_SPEC: dict[str, tuple[str, str, Callable[[list[dict[str, Any]]], list[dict[str, Any]]]]] = {
    "up": ("limit_up_repo", "latest_limit_up_stock_date", _to_core_facts_up),
    "down": ("limit_down_repo", "latest_limit_down_stock_date", _to_core_facts_down),
}

#: 事实读取函数名（两个方向各自不同，同样按名字在调用期取）。
_FACTS_FN = {
    "up": "list_limit_up_stock_facts_in_range",
    "down": "list_limit_down_stock_facts_in_range",
}


def _empty_buckets() -> list[dict[str, Any]]:
    return lifecycle_core.build_age_buckets([])


def _empty_lifecycle(days: int, direction: Direction, *, degraded_reason: str) -> dict[str, Any]:
    return {
        "as_of": None,
        "direction": direction,
        "window": {"days": days, "start": None, "end": None, "samples": 0},
        "total": 0,
        "buckets": _empty_buckets(),
        "episodes": [],
        "degraded_reason": degraded_reason,
    }


def _empty_movers(
    direction: Direction, *, degraded_reason: str | None, as_of: date | None = None
) -> dict[str, Any]:
    return {
        "as_of": as_of,
        "as_of_prev": None,
        "direction": direction,
        "source": "local_calc",
        **lifecycle_core.diff_movers([], []),
        "missing_dates": [],
        "degraded_reason": degraded_reason,
    }


def _spec(
    direction: Direction,
) -> tuple[Any, Callable[..., Any], Callable[..., Any], Callable[..., Any]]:
    """方向 → (仓库模块, as_of 函数, 事实读取函数, 映射)。

    仓库模块在**调用期**从本模块的全局名解析（`limit_up_repo` / `limit_down_repo`），
    而不是 import 期捕获：仓库层测试的标准手法是 `monkeypatch.setattr(svc, "limit_up_repo", fake)`，
    一旦捕获函数引用，这种替换会静默失效。
    """
    if direction not in _SPEC:
        raise ValueError(f"direction must be 'up' or 'down', got {direction!r}")
    repo_global, latest_name, mapper = _SPEC[direction]
    repo = globals()[repo_global]
    return repo, getattr(repo, latest_name), getattr(repo, _FACTS_FN[direction]), mapper


async def get_lifecycle(
    db: AsyncSession,
    *,
    direction: Direction = "up",
    days: int = DEFAULT_DAYS,
    stage: str = "all",
    min_boards: int = 1,
    limit: int = 200,
    sort: str = "hot",
) -> dict[str, Any]:
    """`GET /market/limit-up/lifecycle` 的服务装配（两个方向共用）。"""
    if days not in ALLOWED_DAYS:
        raise ValueError(f"days must be one of {list(ALLOWED_DAYS)}, got {days}")
    if sort not in lifecycle_core.SORTS:
        raise ValueError(f"sort must be one of {list(lifecycle_core.SORTS)}, got {sort!r}")
    repo, latest, fetch, mapper = _spec(direction)

    as_of = await latest(db)
    if as_of is None:
        return _empty_lifecycle(days, direction, degraded_reason="no_fact_rows")

    # 交易日历两个方向同源（都取自 daily_quotes），但走**方向自己的**仓库：仓库替换
    # （测试/未来换成别的存储）必须整体一致，不能一半 up 一半 down。
    trade_dates = await repo.list_recent_trade_dates(db, as_of, days)
    if not trade_dates:
        return _empty_lifecycle(days, direction, degraded_reason="no_fact_rows")

    facts = mapper(await fetch(db, trade_dates[0], trade_dates[-1]))

    fact_dates = sorted({f["trade_date"] for f in facts if f.get("trade_date") is not None})
    fact_date_set = set(fact_dates)
    missing_dates = [d for d in trade_dates if d not in fact_date_set]

    episodes = lifecycle_core.build_episodes(facts, fact_dates)
    filtered = [
        e for e in episodes if e.boards >= min_boards and (stage == "all" or e.stage == stage)
    ]
    ordered = lifecycle_core.sort_episodes(filtered, sort)

    return {
        "as_of": as_of,
        "direction": direction,
        "window": {
            "days": days,
            "start": fact_dates[0] if fact_dates else None,
            "end": fact_dates[-1] if fact_dates else None,
            "samples": len(fact_dates),
        },
        "total": len(filtered),
        "buckets": lifecycle_core.build_age_buckets(filtered),
        "episodes": [e.as_dict() for e in ordered[:limit]],
        "degraded_reason": (
            "no_fact_rows" if not facts else ("facts_gap" if missing_dates else None)
        ),
    }


async def get_movers(
    db: AsyncSession,
    *,
    direction: Direction = "up",
    trade_date: date | None = None,
    limit: int = 40,
    mode: Literal["close", "intraday"] = "close",
) -> dict[str, Any]:
    """`GET /market/limit-up/movers` 的服务装配。

    `mode=intraday`（仅涨停方向）：读东财涨停池构造**盘中**分组（不落库、口径自曝
    `intraday_partial`）；池不可用 → 回落收盘口径并标 `intraday_fallback=True`。
    """
    if mode == "intraday":
        if direction != "up":
            raise ValueError("mode=intraday only supports direction=up")
        return await _intraday_movers(db, direction=direction, limit=limit)

    repo, latest, fetch, mapper = _spec(direction)

    as_of = trade_date or await latest(db)
    if as_of is None:
        return _empty_movers(direction, degraded_reason="no_fact_rows")

    dates = await repo.list_recent_trade_dates(db, as_of, MOVERS_WINDOW_DAYS)
    if as_of not in dates:
        return _empty_movers(direction, degraded_reason="date_not_found", as_of=as_of)

    facts = mapper(await fetch(db, dates[0], dates[-1]))
    result = lifecycle_core.diff_movers(facts, dates, limit=limit)

    fact_dates = {f["trade_date"] for f in facts if f.get("trade_date") is not None}
    missing_dates = [d for d in dates if d <= as_of and d not in fact_dates]
    facts_on_as_of = any(f.get("trade_date") == as_of for f in facts)

    return {
        "as_of": as_of,
        "as_of_prev": dates[-2] if len(dates) > 1 else None,
        "direction": direction,
        "source": "local_calc",
        **result,
        "missing_dates": missing_dates,
        "degraded_reason": (
            "no_fact_rows" if not facts_on_as_of else ("facts_gap" if missing_dates else None)
        ),
    }


async def _intraday_movers(db: AsyncSession, *, direction: Direction, limit: int) -> dict[str, Any]:
    """盘中异动：东财涨停池 → 分组；池不可用回落收盘口径（标 `intraday_fallback`）。"""
    today = limit_up_service._now_sh().date()
    facts = await intraday_lifecycle.fetch_pool_facts(today.strftime("%Y%m%d"))
    if facts is None:
        fallback = await get_movers(db, direction=direction, limit=limit, mode="close")
        return {**fallback, "intraday_fallback": True}
    payload = intraday_lifecycle.build_intraday_movers(facts, as_of=today.isoformat())
    payload["groups"] = {name: items[:limit] for name, items in payload["groups"].items()}
    payload["intraday_fallback"] = False
    return payload
