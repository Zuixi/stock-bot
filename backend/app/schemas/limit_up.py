"""Limit-up ladder and market sentiment response schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import AsOfQualityBase, PopByName, SymbolName, WindowBase
from app.schemas.market import AsOfQuality

SentimentSource = Literal["local_calc", "eastmoney_intraday"]
HeatCellStatus = Literal["limit_up", "broken", "dropped", "none"]
PERCENTILE_FIELDS = ("zt_count", "broken_rate", "promo_1to2")
MIN_PERCENTILE_SAMPLES = 60
SENTIMENT_METRIC_KEYS = tuple(
    "zt_count zb_count dt_count broken_rate yzt_avg_pct "
    "yzt_avg_open_premium promo_1to2 promo_2to3 max_streak".split()
)
SentimentMetricUnit = Literal["count", "board", "ratio", "pct"]
SentimentMetricGroup = Literal["breadth", "money", "promotion", "space"]
_RegimeTone = Literal["cold", "neutral", "hot", "extreme", "muted"]


class _SentimentSnapBase(BaseModel):
    as_of: date | None
    as_of_quality: AsOfQuality = "partial"
    source: SentimentSource
    degraded_reason: str | None = None
    as_of_label: str | None = None
    intraday_fallback: bool = False


class _ZtCore(BaseModel):
    zt_count: int
    dt_count: int
    zb_count: int
    max_streak: int


class _SentimentCore(_ZtCore):
    broken_rate: float | None = None
    yzt_avg_pct: float | None = None
    yzt_avg_open_premium: float | None = None
    yzt_n: int = 0
    promo_1to2: float | None = None
    promo_2to3: float | None = None
    max_streak: int = 0


class _MetricHead(BaseModel):
    key: str
    label: str
    unit: SentimentMetricUnit


class _RegimeHead(BaseModel):
    stage: str
    label: str
    tone: _RegimeTone
    days: int


class _Quantiles(BaseModel):
    sample_count: int
    p10: float | None = None
    p25: float | None = None
    p75: float | None = None
    p90: float | None = None


class _AsOfWindow(AsOfQualityBase):
    window: SentimentWindowOut


class LadderStockOut(SymbolName):
    streak: int
    days_span: int | None = None
    boards_in_window: int | None = None
    missing_days: int | None = None
    sw_l1_name: str | None = None
    sw_l3_name: str | None = None
    seal_time: str | None = None
    seal_fund: float | None = None
    break_count: int | None = None


class EchelonOut(BaseModel):
    streak: int
    label: str
    stocks: list[LadderStockOut]


class SentimentKpisOut(_SentimentCore):
    promo_1to2_n: int = 0
    promo_1to2_noisy: bool = True
    promo_2to3_n: int = 0
    promo_2to3_noisy: bool = True


class LimitUpLadderOut(_SentimentSnapBase):
    as_of_prev: date | None
    limits_present: bool
    is_partial: bool
    sw_coverage: float | None = None
    lookback: int
    kpis: SentimentKpisOut | None = None
    echelons: list[EchelonOut] = []


class SectorLimitUpItemOut(BaseModel):
    l3_code: str | None = None
    l3_name: str | None = None
    l1_code: str | None = None
    l1_name: str | None = None
    board_name: str | None = None
    max_streak: int
    leader_symbol: str
    leader_name: str | None = None
    leader_streak: int
    zt_count: int


class SectorLimitUpOut(_SentimentSnapBase):
    unclassified_count: int = 0
    items: list[SectorLimitUpItemOut] = []


class YesterdayLimitUpItemOut(SymbolName):
    prev_streak: int
    today_pct: float | None = None
    today_open_premium: float | None = None
    today_streak: int | None = None
    is_lu: bool = False
    touched: bool = False
    broken: bool = False
    suspended: bool = False
    missing_days: int = 0
    sw_l3_name: str | None = None


class YesterdayLimitUpOut(_SentimentSnapBase):
    as_of_prev: date | None
    kpis: dict[str, Any] = {}
    items: list[YesterdayLimitUpItemOut] = []


class HeatStockCellOut(BaseModel):
    status: HeatCellStatus
    streak: int | None = None


class HeatStockRowOut(SymbolName):
    current_status: HeatCellStatus
    current_streak: int
    max_streak: int
    boards: int
    broken_days: int
    last_limit_up: date | None = None
    cells: list[HeatStockCellOut] = []


class HeatStockWindowOut(BaseModel):
    days: int
    start: date | None = None
    end: date | None = None
    samples: int = 0


class HeatStockHistoryOut(BaseModel):
    as_of: date | None = None
    window: HeatStockWindowOut
    dates: list[date] = []
    min_streak: int = 2
    total: int = 0
    truncated: bool = False
    degraded_reason: Literal["no_fact_rows", "facts_gap"] | None = None
    missing_dates: list[date] = []
    rows: list[HeatStockRowOut] = []


class SentimentCalendarPointOut(_SentimentCore):
    trade_date: date


class SentimentIntradayPointOut(_ZtCore):
    id: int
    trade_date: date
    captured_at: datetime


class SentimentTrendPointOut(SentimentCalendarPointOut):
    promo_1to2_n: int = 0
    promo_2to3_n: int = 0


class SentimentWindowOut(WindowBase):
    pass


class SentimentPercentileOut(PopByName, _Quantiles):
    field: str
    from_: date | None = Field(default=None, alias="from")
    to: date | None = None
    p0: float | None = None
    p50: float | None = None
    p100: float | None = None


class SentimentStreakOut(BaseModel):
    zt_above_median_days: int = 0


class SentimentTrendsOut(_AsOfWindow):
    series: list[SentimentTrendPointOut] = []
    percentile: dict[str, SentimentPercentileOut] | None = None
    streak: SentimentStreakOut = SentimentStreakOut()
    insufficient_history: bool = True


class SentimentWithheldLegOut(BaseModel):
    key: str
    weight: float
    late_arrival: bool
    reason: str | None = None


class SentimentWithheldOut(BaseModel):
    as_of: date
    leg_count: int
    total_legs: int
    effective_weight: float | None = None
    min_effective_weight: float
    missing: list[SentimentWithheldLegOut] | None = None
    missing_reason: str | None = None


class SentimentCompositeOut(BaseModel):
    as_of: date | None = None
    value: float | None = None
    window: int
    sample_count: int = 0
    percentile: float | None = None
    insufficient_history: bool = True
    legs: list[str] | None = None
    leg_count: int = 0
    total_legs: int = 0
    effective_weight: float | None = None
    min_effective_weight: float | None = None
    caliber_version: str | None = None
    expected_as_of: date | None = None
    lag_trading_days: int | None = None
    stale: bool | None = None
    provisional: bool | None = None
    latest_withheld: SentimentWithheldOut | None = None


class SentimentMetricMetaOut(_MetricHead):
    group: SentimentMetricGroup
    hotter_when: Literal["high", "low"]
    caliber: str


class SentimentMetricPointOut(BaseModel):
    trade_date: date
    value: float | None = None
    n: int | None = None
    low_sample: bool = False


class SentimentMetricStatsOut(_Quantiles):
    min: float | None = None
    max: float | None = None
    mean: float | None = None
    median: float | None = None
    std: float | None = None


class SentimentMetricBinOut(PopByName):
    from_: float = Field(alias="from")
    to: float
    count: int


class SentimentMetricStreakOut(BaseModel):
    side: Literal["above", "below"] | None = None
    days: int = 0
    median: float | None = None


class SentimentMetricPeerOut(_MetricHead):
    latest_value: float | None = None
    latest_date: date | None = None
    low_sample: bool = False


class SentimentRegimeInputOut(_MetricHead):
    value: float | None = None
    percentile: float | None = None


class SentimentRegimeCurrentOut(_RegimeHead):
    since: date
    inputs: list[SentimentRegimeInputOut] = []


class SentimentRegimeSegmentOut(PopByName, _RegimeHead):
    from_: date = Field(alias="from")
    to: date


class SentimentRegimeOut(BaseModel):
    version: str
    current: SentimentRegimeCurrentOut | None = None
    segments: list[SentimentRegimeSegmentOut] = []


class SentimentPulseSeriesPointOut(SentimentTrendPointOut):
    pass


class SentimentBenchmarkPointOut(BaseModel):
    trade_date: date
    close: float | None = None
    pct_5d: float | None = None


class SentimentBenchmarkOut(BaseModel):
    ts_code: str
    name: str
    points: list[SentimentBenchmarkPointOut] = []


class SentimentComparisonPointOut(BaseModel):
    trade_date: date
    sentiment_pct: float | None = None
    index_pct: float | None = None
    index_pct_5d: float | None = None


class SentimentDivergenceOut(BaseModel):
    from_: date = Field(alias="from")
    to: date
    days: int
    kind: Literal["sentiment_stronger", "index_stronger"]
    label: str


class SentimentPulseOut(_AsOfWindow):
    series: list[SentimentPulseSeriesPointOut] = []
    regime: SentimentRegimeOut
    benchmark: SentimentBenchmarkOut
    comparison: list[SentimentComparisonPointOut] = []
    divergence: list[SentimentDivergenceOut] = []
    current_divergence: SentimentDivergenceOut | None = None


class SentimentMetricIntervalOut(BaseModel):
    low: float
    high: float
    level: float = 0.95
    n: int
    method: Literal["wilson"] = "wilson"


class SentimentMetricSampleGateOut(BaseModel):
    field: str | None = None
    min_n: int
    excluded_days: int


class SentimentMetricDetailOut(_AsOfWindow):
    metric: SentimentMetricMetaOut
    latest: SentimentMetricPointOut | None = None
    previous: SentimentMetricPointOut | None = None
    delta: float | None = None
    percentile_rank: float | None = None
    stats: SentimentMetricStatsOut | None = None
    distribution: list[SentimentMetricBinOut] = []
    streak: SentimentMetricStreakOut = SentimentMetricStreakOut()
    series: list[SentimentMetricPointOut] = []
    latest_interval: SentimentMetricIntervalOut | None = None
    sample_gate: SentimentMetricSampleGateOut | None = None
    regime: SentimentRegimeOut | None = None
    peers: list[SentimentMetricPeerOut] = []
    insufficient_history: bool = True
