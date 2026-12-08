"""Market-data face response schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import BoardFlowBase, TsStockOut, WindowBase

Attribution = Literal["current_sw_snapshot", "point_in_time"]
LuCountSource = Literal["point_in_time_membership", "unavailable"]


class GlobalIndexCardOut(BaseModel):
    ts_code: str
    name: str
    market: str
    region: str
    session: str
    timezone: str
    currency: str
    price: float | None = None
    change: float | None = None
    pct_change: float | None = None
    spark: list[float] = Field(default_factory=list)
    updated_at: datetime
    data_source: str
    price_source: Literal["realtime", "realtime_sina", "eod", "none"]


class _BoardFlowCounts(BoardFlowBase):
    up_count: int | None = None
    down_count: int | None = None


class SectorMoneyflowOut(_BoardFlowCounts):
    super_large_net: float | None = None
    large_net: float | None = None
    main_net_ratio: float | None = None
    lead_stock_name: str | None = None
    lead_stock_code: str | None = None
    lead_stock_pct: float | None = None


class SectorMoneyflowListOut(BaseModel):
    as_of: str | None = None
    stale_days: int | None = None
    items: list[SectorMoneyflowOut] = Field(default_factory=list)


class SectorTrendPointOut(BaseModel):
    trade_date: date
    main_net_inflow: float | None = None
    pct_change: float | None = None
    up_count: int | None = None
    down_count: int | None = None
    lu_count: int | None = None


class SectorTrendBoardOut(_BoardFlowCounts):
    streak_on_top_n: int = 0
    max_streak_on_top_n: int = 0
    streak_inflow: int = 0
    max_streak_inflow: int = 0
    streak_outflow: int = 0
    max_streak_outflow: int = 0
    series: list[SectorTrendPointOut] = Field(default_factory=list)


class SectorTrendWindowOut(WindowBase):
    observed_days: int = 0


class LeaderChangeOut(BaseModel):
    trade_date: date
    board_code: str
    board_name: str | None = None


class SectorTrendsOut(BaseModel):
    dimension: str
    as_of: date | None = None
    available_from: date | None = None
    attribution: Attribution
    attribution_note: str
    lu_count_source: LuCountSource = "unavailable"
    top_n: int = 20
    window: SectorTrendWindowOut
    boards: list[SectorTrendBoardOut] = Field(default_factory=list)
    missing_days: list[str] = Field(default_factory=list)
    leader_change_count: int = 0
    leader_changes: list[LeaderChangeOut] = Field(default_factory=list)


class _MoneyflowBands(BaseModel):
    main_net: float | None = None
    super_large_net: float | None = None
    large_net: float | None = None
    mid_net: float | None = None
    small_net: float | None = None


class MarketMoneyflowTotalOut(_MoneyflowBands):
    amount: float | None = None


class MarketMoneyflowMarketOut(_MoneyflowBands):
    code: str | None = None
    name: str | None = None
    main_ratio: float | None = None


class MarketMoneyflowDayOut(_MoneyflowBands):
    date: str
    main_ratio: float | None = None
    close: float | None = None
    pct_change: float | None = None
    amount: float | None = None


class MarketMoneyflowTodayOut(BaseModel):
    total: MarketMoneyflowTotalOut
    markets: list[MarketMoneyflowMarketOut] = Field(default_factory=list)


class MarketMoneyflowOut(BaseModel):
    today: MarketMoneyflowTodayOut | None = None
    history: list[MarketMoneyflowDayOut] = Field(default_factory=list)
    history_as_of: str | None = None
    history_stale_days: int | None = None


class NorthboundPointOut(BaseModel):
    date: str
    amount: float | None = None
    amount_kind: Literal["net_buy", "turnover"]


class NorthboundSeriesOut(BaseModel):
    as_of: str | None = None
    stale_days: int | None = None
    source_status: Literal["live", "discontinued"] = "discontinued"
    amount_kind: Literal["net_buy", "turnover", "mixed"] | None = None
    items: list[NorthboundPointOut] = Field(default_factory=list)


class DragonTigerOut(TsStockOut):
    trade_date: str
    close: float | None = None
    pct_change: float | None = None
    turnover_rate: float | None = None
    amount: float | None = None
    l_buy: float | None = None
    l_sell: float | None = None
    l_amount: float | None = None
    net_amount: float | None = None
    reason: str


class BlockTradeOut(TsStockOut):
    trade_date: str
    price: float | None = None
    volume: float | None = None
    amount: float | None = None
    buyer: str | None = None
    seller: str | None = None


class ShareFloatOut(TsStockOut):
    ann_date: str | None = None
    float_date: str
    float_share: float | None = None
    float_ratio: float | None = None
    holder_name: str | None = None
    share_type: str | None = None


class RepurchaseOut(TsStockOut):
    ann_date: str
    proc: str
    end_date: str | None = None
    exp_date: str | None = None
    vol: float | None = None
    amount: float | None = None


class AnnouncementOut(BaseModel):
    announcement_id: str
    sec_code: str
    sec_name: str | None = None
    title: str
    announce_time: str
    category: str
    pdf_url: str | None = None


class DomainFreshnessOut(BaseModel):
    latest_in_db: str | None
    missing_days: list[str]
    partial_days: list[str]
    refetched: list[str]
    status: str


class JobFailureOut(BaseModel):
    job_id: str
    error: str
    at: str


class AdjFactorRepairOut(BaseModel):
    days: list[str]
    rows: int
    failed: int
    unfilled: int = 0
    remaining: int = 0
    error: str | None = None


class CoverageOut(BaseModel):
    domain: str
    table: str
    date_column: str
    row_count: int = 0
    have_days: int = 0
    complete_days: int = 0
    trading_days: int = 0
    cover_pct: float | None = None
    missing_days: list[str] = []
    extra_days: list[str] = []
    first_day: str | None = None
    last_day: str | None = None
    status: str = "ok"
    degraded_trading_calendar: bool = False


class MarketMetricsLegOut(BaseModel):
    key: str
    label: str
    latest: str | None
    lag_trading_days: int | None
    feeds_composite: bool


class MarketMetricsFreshnessOut(BaseModel):
    target: str | None
    checked_at: str | None
    legs: list[MarketMetricsLegOut] = []


class DataFreshnessOut(BaseModel):
    as_of: str
    expected_latest: str | None
    expected_days: int
    universe: int
    calendar_expected_latest: str | None = None
    expected_latest_source: str | None = None
    quotes_symbols_latest: int | None
    degraded_calendar: bool
    apply: bool
    domains: dict[str, DomainFreshnessOut]
    adj_factor_repaired: AdjFactorRepairOut | None = None
    failed_jobs: list[JobFailureOut] = []
    coverage: list[CoverageOut] = []
    market_metrics: MarketMetricsFreshnessOut | None = None


class CommodityItemOut(BaseModel):
    """大宗商品单条品种卡片（核心 + 投资者扩展）。"""

    code: str
    name: str
    category: str
    category_label: str
    venue: str
    unit: str
    currency: str
    scope: Literal["core", "extended"]
    price: float | None = None
    change: float | None = None
    pct_change: float | None = None
    spark: list[float] = Field(default_factory=list)
    trade_date: str | None = None


class CommodityBoardOut(BaseModel):
    as_of: str | None = None
    updated_at: str
    items: list[CommodityItemOut] = Field(default_factory=list)


class FxRateItemOut(BaseModel):
    """外汇市场与美债收益率单卡。"""

    code: str
    name: str
    kind: Literal["fx", "index", "yield"]
    unit: str
    price: float | None = None
    change: float | None = None
    pct_change: float | None = None
    change_unit: Literal["%", "bp"] = "%"
    spark: list[float] = Field(default_factory=list)
    trade_date: str | None = None


class FxBoardOut(BaseModel):
    as_of: str | None = None
    updated_at: str
    items: list[FxRateItemOut] = Field(default_factory=list)


class NorthboundHoldingStockOut(BaseModel):
    symbol: str
    ts_code: str
    name: str
    industry: str
    shares_wan: float
    ratio_pct: float | None = None
    market_value_yi: float | None = None
    qoq_pct: float | None = None


class NorthboundHoldingIndustryOut(BaseModel):
    industry: str
    stock_count: int
    market_value_yi: float | None = None


class NorthboundHoldingsOut(BaseModel):
    as_of: str | None = None
    published_at: str | None = None
    caliber_note: str
    total_stocks: int = 0
    top_holdings: list[NorthboundHoldingStockOut] = Field(default_factory=list)
    top_industries: list[NorthboundHoldingIndustryOut] = Field(default_factory=list)
