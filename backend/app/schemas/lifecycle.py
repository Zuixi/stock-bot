"""涨停生命周期（episode）/ 当日异动 / 溢价统计的读面契约。

字段口径：

- 日期一律 ``date``（pydantic 可直接吃服务层给的 ``date`` 或 ISO 字符串）。
- **缺失 ≠ 0**：封板时间、封单额、炸板次数、封单占比等上游可能没给的量一律
  ``Optional``，缺省 ``None``；聚合指标同理。
- 生命周期/异动支持 `direction=up|down`（跌停复用同一 episode 引擎，字段映射在
  `lifecycle_read_service`）；`mode=intraday` 仅涨停侧（东财涨停池，无历史窗口）。
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel

#: episode 当前阶段：首板 / 连板 / 炸板 / 断板 / 沉默。
EpisodeStage = Literal["first", "board", "broken", "dropped", "silent"]
#: 排序预设：热度 / 空间 / 退潮 / 新进。
LifecycleSort = Literal["hot", "space", "fade", "new"]


class LifecycleEpisodeOut(BaseModel):
    """一只股票的一轮热门期。"""

    episode_id: str
    symbol: str
    name: str
    start_date: date
    end_date: date
    days: int
    boards: int
    broken_days: int
    dropped_days: int
    max_streak: int
    stage: EpisodeStage
    still_hot: bool
    age: int
    seal_time_first: str | None = None
    seal_fund_latest: float | None = None
    seal_ratio_latest: float | None = None
    break_count_total: int | None = None


class LifecycleAgeBucketOut(BaseModel):
    key: str
    label: str
    count: int


class LifecycleWindowOut(BaseModel):
    """窗口自描述：只描述**被采样**的交易日（samples = 有事实的天数）。"""

    days: int
    start: date | None = None
    end: date | None = None
    samples: int = 0


class LifecycleOut(BaseModel):
    as_of: date | None = None
    direction: Literal["up", "down"] = "up"
    window: LifecycleWindowOut
    total: int = 0
    buckets: list[LifecycleAgeBucketOut] = []
    episodes: list[LifecycleEpisodeOut] = []
    degraded_reason: Literal["no_fact_rows", "facts_gap"] | None = None


class MoverItemOut(BaseModel):
    symbol: str
    name: str
    streak: int
    seal_time: str | None = None
    seal_ratio: float | None = None
    prev_streak: int | None = None


class MoverCountsOut(BaseModel):
    space: int = 0
    promoted: int = 0
    first: int = 0
    revived: int = 0
    broken: int = 0
    dropped: int = 0


class MoverGroupsOut(BaseModel):
    space: list[MoverItemOut] = []
    promoted: list[MoverItemOut] = []
    first: list[MoverItemOut] = []
    revived: list[MoverItemOut] = []
    broken: list[MoverItemOut] = []
    dropped: list[MoverItemOut] = []


class MoversOut(BaseModel):
    as_of: date | None = None
    as_of_prev: date | None = None
    direction: Literal["up", "down"] = "up"
    source: Literal["local_calc", "eastmoney_intraday"] = "local_calc"
    counts: MoverCountsOut = MoverCountsOut()
    groups: MoverGroupsOut = MoverGroupsOut()
    missing_dates: list[date] = []
    degraded_reason: (
        Literal["no_fact_rows", "facts_gap", "date_not_found", "intraday_partial"] | None
    ) = None
    #: 盘中池不可用 → 响应体是**收盘**口径（前端必须显示"已回落收盘"，不得当作盘中态）。
    intraday_fallback: bool = False


# ── premium-stats（镜像 premium_stats_service 的 dict 键，逐字对齐）──────────────


class PremiumAggregateOut(BaseModel):
    n: int = 0
    open_win_rate: float | None = None
    avg_open_premium: float | None = None
    avg_next_pct: float | None = None
    promotion_rate: float | None = None
    low_sample: bool = True


class PremiumBucketOut(BaseModel):
    key: str
    label: str


class PremiumCellOut(PremiumAggregateOut):
    seal_bucket: str
    board_bucket: str


class PremiumStatsOut(BaseModel):
    as_of: date | None = None
    window: LifecycleWindowOut
    seal_buckets: list[PremiumBucketOut] = []
    board_buckets: list[PremiumBucketOut] = []
    overall: PremiumAggregateOut = PremiumAggregateOut()
    cells: list[PremiumCellOut] = []
    samples: int = 0
    degraded_reason: Literal["no_fact_rows", "no_samples", "facts_gap"] | None = None
