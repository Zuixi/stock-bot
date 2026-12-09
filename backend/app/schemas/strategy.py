"""Pydantic schemas for Strategy Engine (/api/v1/strategies)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import OrmModel

WeightingMode = Literal["confidence", "inverse_vol", "equal", "industry_cap"]
SignalAction = Literal["buy", "add", "hold", "trim", "exit"]
ConfidenceGrade = Literal["A", "B", "C"]


class UniverseRules(BaseModel):
    exclude_st: bool = True
    exclude_new_days: int = Field(default=180, ge=0, le=1000)
    exclude_unlock_days: int = Field(default=30, ge=0, le=180)
    exclude_regulatory: bool = True
    exclude_company_red_flags: bool = True
    exclude_bse: bool = False
    min_avg_amount_yi: float = Field(default=0.8, ge=0.0, le=50.0)
    sw_l1_allow: list[str] = Field(default_factory=list)


class FactorRules(BaseModel):
    max_pe_ttm: float | None = Field(default=30.0, ge=1.0, le=300.0)
    min_roe: float | None = Field(default=14.0, ge=-50.0, le=100.0)
    min_ocf_to_net_profit: float | None = Field(default=None, ge=-5.0, le=10.0)
    max_pb: float | None = Field(default=None, ge=0.2, le=50.0)
    min_dv_ratio: float | None = Field(default=None, ge=0.0, le=20.0)
    min_trend_r2: float | None = Field(default=0.35, ge=0.0, le=1.0)
    require_ma_bullish: bool = False
    weight_quality: float = Field(default=0.35, ge=0.0, le=1.0)
    weight_value: float = Field(default=0.30, ge=0.0, le=1.0)
    weight_trend: float = Field(default=0.20, ge=0.0, le=1.0)
    weight_liquidity: float = Field(default=0.15, ge=0.0, le=1.0)


class RegimeOverlayRules(BaseModel):
    cold_max_pos: float = Field(default=0.35, ge=0.0, le=1.0)
    warming_max_pos: float = Field(default=0.80, ge=0.0, le=1.0)
    neutral_max_pos: float = Field(default=0.70, ge=0.0, le=1.0)
    hot_max_pos: float = Field(default=0.60, ge=0.0, le=1.0)
    cooling_max_pos: float = Field(default=0.45, ge=0.0, le=1.0)
    stop_loss_pct: float = Field(default=10.0, ge=3.0, le=35.0)
    max_single_weight: float = Field(default=0.12, ge=0.03, le=0.35)
    max_industry_weight: float = Field(default=0.25, ge=0.05, le=0.60)
    max_holdings: int = Field(default=12, ge=3, le=30)
    weighting_mode: WeightingMode = "confidence"


class StrategyConfig(BaseModel):
    universe: UniverseRules = Field(default_factory=UniverseRules)
    factors: FactorRules = Field(default_factory=FactorRules)
    regime: RegimeOverlayRules = Field(default_factory=RegimeOverlayRules)


class StrategyItemOut(OrmModel):
    id: str
    name: str
    description: str
    style_tag: str
    is_template: bool
    base_template_key: str
    config: StrategyConfig
    updated_at: datetime | None = None


class StrategyListOut(BaseModel):
    items: list[StrategyItemOut]


class StrategyCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=400)
    base_template_key: str = Field(default="garp_quality", min_length=1, max_length=32)
    config: StrategyConfig = Field(default_factory=StrategyConfig)


class StrategyUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=400)
    config: StrategyConfig | None = None


class StrategyEvaluateIn(BaseModel):
    config: StrategyConfig = Field(default_factory=StrategyConfig)
    strategy_id: str | None = None
    benchmark: str = Field(default="000300.SH", min_length=1, max_length=16)
    compare_watchlist: bool = True
    held_symbols: list[str] | None = None


class FunnelStageOut(BaseModel):
    key: str
    label: str
    count: int
    ratio_pct: float
    hint: str


class DimensionScoreOut(BaseModel):
    key: str
    label: str
    score: float


class StrategyHoldingSignalOut(BaseModel):
    symbol: str
    ts_code: str
    name: str
    exchange: str
    sw_l1: str | None = None
    action: SignalAction
    confidence: ConfidenceGrade
    target_weight_pct: float
    score: float
    close: float | None = None
    change_pct: float | None = None
    pe_ttm: float | None = None
    pb: float | None = None
    roe: float | None = None
    ocf_to_net_profit: float | None = None
    dv_ratio: float | None = None
    trend_r2: float | None = None
    annual_volatility: float | None = None
    reason: str
    invalidation: str
    dimensions: list[DimensionScoreOut]
    basis: list[str]


class IndustryExposureOut(BaseModel):
    sw_l1: str
    weight_pct: float
    benchmark_pct: float
    active_pct: float
    count: int


class CorrelationPairOut(BaseModel):
    symbol_a: str
    name_a: str
    symbol_b: str
    name_b: str
    corr: float
    warning: bool


class RegimeSnapshotOut(BaseModel):
    state: str
    available: bool
    duration_days: int | None = None
    sentiment_pct: float | None = None
    recommended_max_pos_pct: float
    allocated_pos_pct: float
    as_of: str | None = None


class StrategyEvaluateOut(BaseModel):
    as_of: str | None = None
    data_available: bool
    missing_reason: str | None = None
    regime: RegimeSnapshotOut
    funnel: list[FunnelStageOut]
    signals: list[StrategyHoldingSignalOut]
    industry_exposure: list[IndustryExposureOut]
    correlation_pairs: list[CorrelationPairOut]
    portfolio_vol_est_pct: float | None = None
    concentration_hhi: float | None = None
    cash_buffer_pct: float
    watchlist_compared_count: int = 0
    exit_warning_count: int = 0


class StrategyBacktestIn(BaseModel):
    config: StrategyConfig = Field(default_factory=StrategyConfig)
    benchmark: str = Field(default="000300.SH", min_length=1, max_length=16)
    lookback_years: int = Field(default=3, ge=1, le=5)
    oos_ratio: float = Field(default=0.33, ge=0.15, le=0.50)
    rebalance_days: int = Field(default=20, ge=5, le=60)


class BacktestMetricPairOut(BaseModel):
    oos: float | None = None
    is_val: float | None = None
    benchmark: float | None = None


class EquityPointOut(BaseModel):
    date: str
    strategy_nav: float
    benchmark_nav: float
    drawdown_pct: float
    is_oos: bool
    regime_state: str | None = None


class MonthlyReturnRowOut(BaseModel):
    year: int
    is_oos_year: bool
    months: list[float | None]
    annual_pct: float | None = None


class PlateauCellOut(BaseModel):
    roe_min: float
    pe_max: float
    sharpe_oos: float | None = None
    is_current: bool = False


class AuditItemOut(BaseModel):
    key: str
    title: str
    passed: bool
    detail: str


class StrategyBacktestOut(BaseModel):
    as_of: str | None = None
    benchmark: str
    window_from: str | None = None
    window_to: str | None = None
    oos_from: str | None = None
    sample_count: int
    insufficient_sample: bool
    missing_reason: str | None = None
    cagr_pct: BacktestMetricPairOut
    alpha_pct: BacktestMetricPairOut
    sharpe: BacktestMetricPairOut
    max_drawdown_pct: BacktestMetricPairOut
    win_rate_pct: BacktestMetricPairOut
    turnover_annual: float | None = None
    equity_curve: list[EquityPointOut]
    monthly_returns: list[MonthlyReturnRowOut]
    plateau: list[PlateauCellOut]
    audit: list[AuditItemOut]
    cost_note: str
