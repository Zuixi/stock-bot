"""盘中涨停口径的**生命周期/异动**视图（`mode=intraday`）。

为什么不复用收盘事实表：盘中事实尚未落库（盘后 job 才写 `market_limit_up_stock_daily`），
而短线选手在 9:30–15:00 要看的是**现在**谁在板、谁炸了。唯一可用真源是东财涨停池
（`fetch_limit_up_pool`，含封板时间/封单/炸板次数三列）。

三条纪律：

1. **不落库**：盘中行只存在于响应里（`source="eastmoney_intraday"`），绝不写事实表 ——
   收盘判定列恒由交易所限价算出，盘中池的连板数/封板时间只是一份**时点快照**。
2. **口径要自曝**：盘中只有"今天"这一层，没有历史窗口，所以 `first`（首板）与 `revived`
   （回归首板）无法区分、`dropped`（断板）也无法从池里得到 → `revived`/`dropped` 恒空，
   并置 `degraded_reason="intraday_partial"`。绝不猜。
3. **池不可用就回落**：抓取失败 → 返回 `None`，调用方回落收盘口径并标 `intraday_fallback=true`
   （与 `limit_up_service.get_snapshot` 的既有行为一致）。
"""

from __future__ import annotations

from typing import Any

from app.services import intraday_sentiment_service

#: 盘中行固定字段（与收盘事实的形状对齐，让 `lifecycle_core.diff_movers` 直接可用）。
#: `prev_is_lu` 盘中无法得知（池里没有"昨日是否涨停"这一列）→ 恒 False；因此
#: `dropped` 组为空，见模块 docstring 第 2 条。
INTRADAY_DEGRADED_REASON = "intraday_partial"


async def fetch_pool_facts(trade_date: str) -> list[dict[str, Any]] | None:
    """东财涨停池 → 与收盘事实同形状的盘中行；池不可用 → `None`。"""
    try:
        pool = await intraday_sentiment_service.fetch_intraday_pool(trade_date)
    except Exception:  # noqa: BLE001 — 盘中池失败必须回落，不能把首页打成 500
        return None
    if not pool:
        return None
    facts: list[dict[str, Any]] = []
    for row in pool:
        symbol = row.get("symbol")
        if not symbol:
            continue
        streak = row.get("streak")
        facts.append(
            {
                "symbol": str(symbol),
                "name": row.get("name") or str(symbol),
                "is_lu": True,  # 池内=盘中已封板
                "is_zb": False,
                "prev_is_lu": False,  # 池中无此列（见 docstring）
                "streak": int(streak) if streak is not None else 1,
                "seal_time": row.get("seal_time"),
                "seal_fund": row.get("seal_fund"),
                "break_count": row.get("break_count"),
                # 流通市值盘中池不提供 → None（封单比在盘中恒"—"，不编）
                "circ_mv": None,
            }
        )
    return facts


def build_intraday_movers(facts: list[dict[str, Any]], *, as_of: str) -> dict[str, Any]:
    """盘中异动分组（复用收盘同一套分组口径，只补时点标注与降级原因）。

    `facts` 为空 → 全零分组 + `no_fact_rows`。
    """
    from app.services import lifecycle_core

    groups: dict[str, list[dict[str, Any]]] = {
        "space": [],
        "promoted": [],
        "first": [],
        "revived": [],
        "broken": [],
        "dropped": [],
    }
    for fact in facts:
        streak = int(fact.get("streak") or 1)
        group = "space" if streak >= 4 else ("promoted" if streak >= 2 else "first")
        groups[group].append(
            {
                "symbol": fact["symbol"],
                "name": fact["name"],
                "streak": streak,
                "seal_time": fact.get("seal_time"),
                "seal_ratio": lifecycle_core.seal_ratio(fact.get("seal_fund"), fact.get("circ_mv")),
                "prev_streak": streak - 1 if streak >= 2 else None,
            }
        )

    def hot_key(item: dict[str, Any]) -> tuple[Any, ...]:
        seal_time = item["seal_time"]
        ratio = item["seal_ratio"]
        return (
            -item["streak"],
            (1, "") if seal_time is None else (0, seal_time),
            (1, 0.0) if ratio is None else (0, -ratio),
            item["symbol"],
        )

    for name in ("space", "promoted", "first"):
        groups[name].sort(key=hot_key)

    counts = {name: len(items) for name, items in groups.items()}
    return {
        "as_of": as_of,
        "as_of_prev": None,
        "direction": "up",
        "source": "eastmoney_intraday",
        "counts": counts,
        "groups": groups,
        "missing_dates": [],
        "degraded_reason": INTRADAY_DEGRADED_REASON if facts else "no_fact_rows",
    }
