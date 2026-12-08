"""涨停生命周期读面：`/market/limit-up/lifecycle` / `movers` / `premium-stats`。

三个端点都是**公开读**（与 `/market` 其余面片一致，无鉴权），全部读时计算/读穿缓存，
不物化新表。

方向与模式先冻结契约再分任务放开：

- `direction` 接受 `up`（涨停）与 `down`（跌停，读 `market_limit_down_stock_daily`）；
- `mode` 接受 `close`（本地收盘口径）/ `intraday`（东财涨停池时点快照，不落库）；
  `intraday` 只支持 `direction=up`（跌停无盘中池），其它组合 → 422。

盘中响应必须显式标注：`source="eastmoney_intraday"` + `degraded_reason="intraday_partial"`
（池里没有历史，`revived`/`dropped` 恒空）；池不可用 → `intraday_fallback=true` 且回落收盘口径。
跌停方向没有东财增强列（封板/封单/炸板次数），响应里这些字段恒 `null`。
"""

from __future__ import annotations

from datetime import date as date_cls
from enum import IntEnum
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import CacheDep, DbDep
from app.schemas.lifecycle import LifecycleOut, MoversOut, PremiumStatsOut
from app.services import lifecycle_read_service, premium_stats_service

router = APIRouter(prefix="/market/limit-up", tags=["market-data"])


class LifecycleDays(IntEnum):
    """生命周期窗口固定档位。

    用 `IntEnum` 而不是 `Literal[15, ...]`：pydantic v2 不会把 query string `"45"`
    强转成 int 再匹配 Literal（实测 422 `literal_error`），IntEnum 才会按值解析。
    """

    D15 = 15
    D30 = 30
    D45 = 45
    D60 = 60
    D90 = 90


class PremiumDays(IntEnum):
    """次日溢价窗口固定档位（缓存键按 days 分片，任意整数会放大冷键数量）。"""

    D30 = 30
    D45 = 45
    D60 = 60
    D90 = 90
    D120 = 120
    D250 = 250


@router.get("/lifecycle", response_model=LifecycleOut)
async def get_lifecycle_endpoint(
    db: DbDep,
    # 与 `lifecycle_read_service.ALLOWED_DAYS` 逐字对齐：服务只认固定档位，
    # 路由若继续接受 15..90 任意值会出现「Swagger 合法、调用仍 422」的自相矛盾。
    days: LifecycleDays = Query(default=LifecycleDays.D45),
    stage: Literal["all", "first", "board", "broken", "dropped"] = "all",
    min_boards: int = Query(default=1, ge=1, le=10),
    limit: int = Query(default=200, ge=1, le=500),
    sort: Literal["hot", "space", "fade", "new"] = "hot",
    direction: Literal["up", "down"] = "up",
) -> LifecycleOut:
    """热门期（episode）列表 + 年龄分布。`total` 是过滤后总数，`episodes` 才截断。"""
    try:
        payload = await lifecycle_read_service.get_lifecycle(
            db,
            direction=direction,
            days=int(days),
            stage=stage,
            min_boards=min_boards,
            limit=limit,
            sort=sort,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return LifecycleOut.model_validate(payload)


@router.get("/movers", response_model=MoversOut)
async def get_movers_endpoint(
    db: DbDep,
    date: str | None = Query(default=None, description="ISO 日期，缺省=表内最新交易日"),
    limit: int = Query(default=40, ge=1, le=100),
    mode: Literal["close", "intraday"] = "close",
    direction: Literal["up", "down"] = "up",
) -> MoversOut:
    """当日异动分组（空间板/晋级/首板/反包/炸板/断板），每组独立截断。"""
    try:
        trade_date = date_cls.fromisoformat(date) if date else None
    except ValueError:
        raise HTTPException(
            status_code=400, detail="date must be ISO format, e.g. 2026-09-02"
        ) from None
    try:
        payload = await lifecycle_read_service.get_movers(
            db, direction=direction, trade_date=trade_date, limit=limit, mode=mode
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return MoversOut.model_validate(payload)


@router.get("/premium-stats", response_model=PremiumStatsOut)
async def get_premium_stats_endpoint(
    db: DbDep,
    cache: CacheDep,
    # 固定档位而不是 30..250 任意整数：缓存键按 `(days, as_of)` 存，任意值会放大成
    # 200+ 个冷键（每个 ~460ms 全窗查询），公开端点无需为此留口子。
    days: PremiumDays = Query(default=PremiumDays.D120),
) -> PremiumStatsOut:
    """封板时间 × 连板高度的次日溢价统计（`low_sample` 显式标出小样本）。"""
    try:
        payload = await premium_stats_service.get_premium_stats(db, cache, days=int(days))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return PremiumStatsOut.model_validate(payload)
