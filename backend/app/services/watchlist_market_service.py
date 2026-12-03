"""自选 × 今日涨停态 叠加读面（只读、零新表、零迁移）。

与 `limit_up_stock_history_service`（矩阵）和 `lifecycle_core`（episode 折叠）的分工：

- 事实唯一的来源仍是 `market_limit_up_stock_daily`（窄投影走
  `limit_up_repo.list_limit_up_stock_facts_in_range`）；
- 「是什么状态 / 变没变」的判定在这里**按用户自选的代码**做，不重算全市场；
- episode 折叠直接复用 `lifecycle_core.build_episodes`，本模块只负责「取哪一轮」
  （同股多轮时取 `end_date` 最大的那轮 = 最近这轮），不复制切分口径。

三条纪律（与既有读面一致）：

1. **不缓存**：单条范围查询 + Python 聚合（20 日实测 ~9ms 量级）；缓存只会让回补/
   盘中重算后的结果延迟可见，而「刚加的自选马上有状态」是本读面的验收标准。
2. **缺失 ≠ 0**：无事实行的票 `status="none"` / `streak=0`，`seal_ratio` / `seal_time`
   保持 `None`；`circ_mv` 或 `seal_fund` 缺一个就不算比值（绝不填 0）。
3. **用户永远看得见自己的代码**：事实表空（`as_of is None`）时仍逐只返回 symbol，
   只把 `degraded_reason` 置 `no_fact_rows`——空列表会被前端读成「自选没了」。
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import CacheClient
from app.repositories import limit_up_repo
from app.services import intraday_lifecycle, limit_up_service, watchlist_service
from app.services.lifecycle_core import Episode, build_episodes, seal_ratio

#: 默认窗口交易日数（路由层 `days` 默认值的单一来源）。
DEFAULT_DAYS = 20


def _status(fact: dict[str, Any]) -> str:
    """当日事实行 → 状态。顺序即优先级（`prev_is_lu` 可与 `is_lu` 同真）。"""
    if fact.get("is_lu"):
        return "limit_up"
    if fact.get("is_zb"):
        return "broken"
    if fact.get("prev_is_lu"):
        return "dropped"
    return "none"


def _changed(fact: dict[str, Any], *, had_earlier_lu: bool) -> str | None:
    """当日变化分类；只有**当日有事实行**的票才可能有 `changed`。

    `had_earlier_lu` 是「窗口内 `as_of` 之前有过 `is_lu` 行」——决定首板算 `new` 还是
    `revived`（窗口外的历史不参与：窗口外的「以前连过板」无法与窗口外的缺口区分）。
    """
    streak = int(fact.get("streak") or 0)
    if fact.get("is_lu"):
        if streak >= 2:
            return "promoted"
        if streak == 1:
            return "revived" if had_earlier_lu else "new"
        return None
    if fact.get("is_zb"):
        return "broken"
    if fact.get("prev_is_lu"):
        return "dropped"
    return None


def _episode_payload(episode: Episode) -> dict[str, Any]:
    """episode → 契约子集（只回前端要的 6 个字段）。"""
    return {
        "start_date": episode.start_date,
        "days": episode.days,
        "boards": episode.boards,
        "max_streak": episode.max_streak,
        "age": episode.age,
        "stage": episode.stage,
    }


def _sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    """异动优先 → 连板高 → 最近涨停新 → 代码（末键保证顺序完全确定）。"""
    last = item["last_limit_up"]
    return (
        0 if item["changed"] is not None else 1,
        -int(item["streak"]),
        1 if last is None else 0,
        -(last.toordinal() if isinstance(last, date) else 0),
        str(item["symbol"]),
    )


async def get_market_status(
    db: AsyncSession,
    cache: CacheClient,
    user_id: uuid.UUID | str,
    *,
    days: int = DEFAULT_DAYS,
    mode: str = "close",
) -> dict[str, Any]:
    """自选列表 + 今日涨停态 + 最近一轮 episode（返回 **未缓存** 的 JSON 安全 dict）。

    日期沿用 `date` 对象（由路由层的 pydantic 模型序列化）；本模块不 `json.dumps`
    也不写 Redis，所以不需要提前转 ISO 字符串。
    """
    watchlists = await watchlist_service.list_user_watchlists(db, cache, user_id)

    # 扁平化：同一代码出现在多张自选表时**只留首见那条**（顺序、note、watchlist_id 都取
    # 首见，保证「哪个列表里先看到就按哪个列表说」）。
    symbols: list[str] = []
    meta: dict[str, dict[str, Any]] = {}
    for watchlist in watchlists:
        for wl_item in watchlist.items:
            symbol = str(wl_item.symbol)
            if symbol in meta:
                continue
            symbols.append(symbol)
            meta[symbol] = {
                "note": wl_item.notes,
                "watchlist_id": str(watchlist.id),
            }

    as_of = await limit_up_repo.latest_limit_up_stock_date(db)

    if not symbols:
        return {
            "as_of": as_of,
            "source": "local_calc",
            "items": [],
            "changed_count": 0,
            "degraded_reason": "no_watchlist",
        }

    if as_of is None:
        # 事实表整表空（回补未跑）：仍然逐只回 symbol，前端要能列出用户的自选。
        return {
            "as_of": None,
            "source": "local_calc",
            "items": [
                {
                    "symbol": symbol,
                    "name": symbol,
                    "note": meta[symbol]["note"],
                    "watchlist_id": meta[symbol]["watchlist_id"],
                    "status": "none",
                    "streak": 0,
                    "seal_time": None,
                    "seal_ratio": None,
                    "changed": None,
                    "last_limit_up": None,
                    "episode": None,
                }
                for symbol in symbols
            ],
            "changed_count": 0,
            "degraded_reason": "no_fact_rows",
        }

    payload = await _close_status(db, symbols, meta, as_of, days)
    if mode != "intraday":
        return payload
    return await _overlay_intraday(payload)


async def _close_status(
    db: AsyncSession,
    symbols: list[str],
    meta: dict[str, dict[str, Any]],
    as_of: date,
    days: int,
) -> dict[str, Any]:
    """收盘口径（事实表）——`mode=close` 的完整结果，也是盘中回落时的底稿。"""
    trade_dates = await limit_up_repo.list_recent_trade_dates(db, as_of, days)
    facts: list[dict[str, Any]] = []
    if trade_dates:
        facts = await limit_up_repo.list_limit_up_stock_facts_in_range(
            db, trade_dates[0], trade_dates[-1]
        )

    # 只保留自选代码（查询是整窗窄投影，一只票一行的过滤放 Python 比把 100+ 个 symbol
    # 塞进 SQL IN 更稳：自选数量无上限，IN 列表会在参数上限上炸）。
    watched = set(symbols)
    facts = [f for f in facts if str(f["symbol"]) in watched]

    # 切段窗口必须是**市场交易日** `trade_dates`，不能由「自选过滤后的事实日」推导：
    # 否则没有事实行的交易日会被当成不存在——单只自选在窗口末日无事实时返回
    # `age=0 / still_hot=true`，中间缺一天也会被误并成同一轮。episode 的"连续"是
    # 交易日序号连续，事实行集只决定哪些日子算 hot（2026-12 review）。
    episodes = build_episodes(facts, trade_dates)

    latest_episode: dict[str, Episode] = {}
    for current_episode in episodes:
        known_episode = latest_episode.get(current_episode.symbol)
        # `>=` 让同 end_date 的重复（理论上不会出现）也确定：保留 build 顺序最后一个。
        if known_episode is None or current_episode.end_date >= known_episode.end_date:
            latest_episode[current_episode.symbol] = current_episode

    today_facts: dict[str, dict[str, Any]] = {
        str(f["symbol"]): f for f in facts if f["trade_date"] == as_of
    }
    last_limit_up: dict[str, date] = {}
    earlier_lu: set[str] = set()
    for row in facts:
        if not row.get("is_lu"):
            continue
        symbol = str(row["symbol"])
        trade_date = row["trade_date"]
        known = last_limit_up.get(symbol)
        if known is None or trade_date > known:
            last_limit_up[symbol] = trade_date
        if trade_date < as_of:
            earlier_lu.add(symbol)

    items: list[dict[str, Any]] = []
    for symbol in symbols:
        today = today_facts.get(symbol)
        latest = latest_episode.get(symbol)
        # 名字优先用事实行的 `COALESCE(stocks.name, symbol)`；无当日行时退到 episode
        # 的名字，再退到代码本身（不用代码当名字渲染成空白）。
        name = (today or {}).get("name") or (latest.name if latest else symbol)
        item: dict[str, Any] = {
            "symbol": symbol,
            "name": str(name),
            "note": meta[symbol]["note"],
            "watchlist_id": meta[symbol]["watchlist_id"],
            "status": "none",
            "streak": 0,
            "seal_time": None,
            "seal_ratio": None,
            "changed": None,
            "last_limit_up": last_limit_up.get(symbol),
            "episode": _episode_payload(latest) if latest else None,
        }
        if today is not None:
            item["status"] = _status(today)
            item["streak"] = int(today.get("streak") or 0)
            item["seal_time"] = today.get("seal_time")
            item["seal_ratio"] = seal_ratio(today.get("seal_fund"), today.get("circ_mv"))
            item["changed"] = _changed(today, had_earlier_lu=symbol in earlier_lu)
        items.append(item)

    items.sort(key=_sort_key)

    return {
        "as_of": as_of,
        "source": "local_calc",
        "items": items,
        "changed_count": sum(1 for item in items if item["changed"] is not None),
        "degraded_reason": None,
    }


async def _overlay_intraday(payload: dict[str, Any]) -> dict[str, Any]:
    """盘中叠加：以收盘结果为底稿，用东财涨停池覆写**今日**状态。

    盘中池是「此刻谁在板」的唯一真源：池内 → 今日封板；池外 → 今日未封板
    （底稿昨日封板的记 `dropped`，其余 `none`）。**绝不把昨日的 status/streak 原样
    留在 `as_of=今天` 的响应里**（混帧）。`changed` 同口径按今日重算：

    - 池内：streak>=2 → `promoted`；streak==1 → 窗口内此前有涨停则 `revived`，否则 `new`；
    - 池外：底稿昨日为 `limit_up` → `dropped`，其余 `None`（池里没有"炸板池"，
      无法区分"今天没上板"与"上板后打开"）。

    `seal_ratio` 盘中池没有流通市值 → 恒 `None`（不编）；池不可用 → 原样返回收盘结果
    并标 `intraday_fallback`。
    """
    today = limit_up_service._now_sh().date()
    pool_facts = await intraday_lifecycle.fetch_pool_facts(today.strftime("%Y%m%d"))
    if pool_facts is None:
        return {**payload, "intraday_fallback": True}
    by_symbol = {str(f["symbol"]): f for f in pool_facts}
    items: list[dict[str, Any]] = []
    for item in payload["items"]:
        fact = by_symbol.get(item["symbol"])
        if fact is not None:
            streak = int(fact.get("streak") or 1)
            previous_lu = item["last_limit_up"]
            changed = (
                "promoted"
                if streak >= 2
                else ("revived" if previous_lu is not None and previous_lu < today else "new")
            )
            items.append(
                {
                    **item,
                    "status": "limit_up",
                    "streak": streak,
                    "seal_time": fact.get("seal_time"),
                    "seal_ratio": None,
                    "changed": changed,
                    # 此刻就在板 = 最后涨停日就是今天（不能沿用收盘底稿的昨日）。
                    "last_limit_up": today,
                }
            )
            continue
        # 不在今日涨停池：今天的收盘事实尚未落库，底稿的 status/streak 是**昨日**的，
        # 不能留在 as_of=今天 的响应里。
        status = "dropped" if item["status"] == "limit_up" else "none"
        items.append(
            {
                **item,
                "status": status,
                "streak": 0,
                "seal_time": None,
                "seal_ratio": None,
                "changed": "dropped" if status == "dropped" else None,
            }
        )

    items.sort(key=_sort_key)
    return {
        **payload,
        "as_of": today,
        "source": "eastmoney_intraday",
        "items": items,
        "changed_count": sum(1 for item in items if item["changed"] is not None),
        # 池里没有炸板池：池外的 broken/none 无法区分，如实标部分口径。
        "degraded_reason": "intraday_partial",
        "intraday_fallback": False,
    }
