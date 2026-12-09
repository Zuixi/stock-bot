"""Pydantic v2 request and response schemas for /api/v1/risk."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import OrmModel

Severity = Literal["crit", "warn", "info"]
AuditAction = Literal["executed", "overridden", "acknowledged"]
StopSource = Literal["fixed", "atr", "tech_ma20", "custom"]
RiskSource = Literal["portfolio", "watchlist"]
EffectiveSource = Literal["portfolio", "watchlist", "empty"]


class DrawdownTierSchema(BaseModel):
    key: str
    label: str
    min_dd: float
    max_dd: float
    max_pos_pct: float = Field(..., ge=0.0, le=100.0)
    single_cap_pct: float = Field(..., ge=0.0, le=100.0)
    atr_mult_override: float | None = Field(default=None, gt=0.0, le=10.0)
    desc: str = ""


class RiskRuleConfigOut(BaseModel):
    single_position_cap_pct: float = 20.0
    single_sector_cap_pct: float = 30.0
    default_fixed_stop_pct: float = 8.0
    default_atr_multiplier: float = 2.0
    use_ma20_tech_stop: bool = True
    daily_var95_cap_pct: float = 2.5
    vol_budget_pct: float = 28.0
    high_beta_threshold: float = 1.3
    enable_redflag_penetration: bool = True
    drawdown_tiers: list[DrawdownTierSchema]
    updated_at: datetime | None = None


class RiskRuleConfigUpdateIn(BaseModel):
    single_position_cap_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    single_sector_cap_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    default_fixed_stop_pct: float | None = Field(default=None, gt=0.0, le=50.0)
    default_atr_multiplier: float | None = Field(default=None, gt=0.0, le=10.0)
    use_ma20_tech_stop: bool | None = None
    daily_var95_cap_pct: float | None = Field(default=None, gt=0.0, le=50.0)
    vol_budget_pct: float | None = Field(default=None, gt=0.0, le=200.0)
    high_beta_threshold: float | None = Field(default=None, gt=0.0, le=5.0)
    enable_redflag_penetration: bool | None = None
    drawdown_tiers: list[DrawdownTierSchema] | None = None


class RiskPositionRecordOut(OrmModel):
    id: str
    symbol: str
    shares: float
    cost_price: float
    fixed_stop_pct: float | None = None
    atr_multiplier: float | None = None
    custom_stop_price: float | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class RiskPortfolioOut(BaseModel):
    id: str | None = None
    name: str
    cash: float
    peak_nav: float | None = None
    positions: list[RiskPositionRecordOut] = Field(default_factory=list)


class RiskPortfolioUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    cash: float | None = Field(default=None, ge=0.0)
    peak_nav: float | None = Field(default=None, gt=0.0)


class RiskPositionUpsertIn(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=10)
    shares: float = Field(..., gt=0.0)
    cost_price: float = Field(..., gt=0.0)
    fixed_stop_pct: float | None = Field(default=None, gt=0.0, le=50.0)
    atr_multiplier: float | None = Field(default=None, gt=0.0, le=10.0)
    custom_stop_price: float | None = Field(default=None, gt=0.0)
    notes: str | None = None


class RiskPositionPatchIn(BaseModel):
    shares: float | None = Field(default=None, gt=0.0)
    cost_price: float | None = Field(default=None, gt=0.0)
    fixed_stop_pct: float | None = Field(default=None, gt=0.0, le=50.0)
    atr_multiplier: float | None = Field(default=None, gt=0.0, le=10.0)
    custom_stop_price: float | None = Field(default=None, gt=0.0)
    notes: str | None = None


class RiskPositionImportIn(BaseModel):
    positions: list[RiskPositionUpsertIn] = Field(default_factory=list)
    replace: bool = False
    cash: float | None = Field(default=None, ge=0.0)
    from_watchlist: bool = False


class RiskPortfolioMetaOut(BaseModel):
    id: str | None = None
    name: str
    cash: float
    equity_value: float
    total_nav: float
    peak_nav: float
    total_position_pct: float
    unrealized_pnl_yuan: float
    unrealized_pnl_pct: float | None = None
    position_count: int


class RiskGlidepathOut(BaseModel):
    current_drawdown_pct: float
    active_tier: DrawdownTierSchema
    tiers: list[DrawdownTierSchema]
    max_position_pct: float
    effective_single_cap_pct: float
    overweight_pct: float
    is_overweight: bool


class RiskKpisOut(BaseModel):
    var_95_pct: float | None = None
    var_95_yuan: float | None = None
    cvar_95_pct: float | None = None
    cvar_95_yuan: float | None = None
    var_99_pct: float | None = None
    annualized_vol_pct: float | None = None
    vol_budget_pct: float
    risk_budget_used_pct: float | None = None
    portfolio_beta: float | None = None
    effective_n: float | None = None
    insufficient_history: bool = False
    missing_reason: str | None = None


class RiskMarketRegimeOut(BaseModel):
    state: str
    since: date | None = None
    duration_days: int | None = None
    as_of: date | None = None
    advice: str


class RiskBreachOut(BaseModel):
    rule_key: str
    rule_label: str
    severity: Severity
    symbol: str | None = None
    name: str | None = None
    detail: str
    trigger_price: float | None = None
    suggested_action: str


class UnderwaterPointOut(BaseModel):
    trade_date: date
    nav: float
    peak_nav: float
    drawdown_pct: float


class RedFlagOut(BaseModel):
    kind: str
    severity: Literal["crit", "warn", "info"]
    label: str
    detail: str


class RiskPositionAnalyticsOut(BaseModel):
    symbol: str
    name: str | None = None
    sector: str | None = None
    shares: float
    cost_price: float
    latest_price: float | None = None
    market_value: float
    weight_nav_pct: float
    weight_equity_pct: float
    pnl_yuan: float | None = None
    pnl_pct: float | None = None
    atr_20: float | None = None
    atr_pct: float | None = None
    ma20: float | None = None
    fixed_stop: float
    atr_stop: float | None = None
    tech_stop: float | None = None
    custom_stop_price: float | None = None
    effective_stop: float
    stop_source: StopSource
    stop_buffer_pct: float | None = None
    beta: float | None = None
    mcr_pct: float | None = None
    days_to_liquidate: float | None = None
    red_flags: list[RedFlagOut] = Field(default_factory=list)


class SectorExposureOut(BaseModel):
    sector: str
    market_value: float
    weight_nav_pct: float
    cap_pct: float
    is_over_cap: bool
    symbols: list[str]


class HighCorrPairOut(BaseModel):
    symbol_a: str
    symbol_b: str
    correlation: float


class CorrelationMatrixOut(BaseModel):
    symbols: list[str]
    matrix: list[list[float | None]]
    high_corr_pairs: list[HighCorrPairOut]
    effective_n: float | None = None
    window_days: int = 60


class RiskDashboardOut(BaseModel):
    as_of: date | None = None
    requested_source: RiskSource
    effective_source: EffectiveSource
    window_days: int
    sample_days: int
    portfolio_meta: RiskPortfolioMetaOut
    glidepath: RiskGlidepathOut
    kpis: RiskKpisOut
    market_regime: RiskMarketRegimeOut
    breaches: list[RiskBreachOut]
    underwater_series: list[UnderwaterPointOut]
    positions: list[RiskPositionAnalyticsOut]
    sector_exposures: list[SectorExposureOut]
    correlation: CorrelationMatrixOut
    unavailable_notes: list[str] = Field(default_factory=list)


class WhatIfRequestIn(BaseModel):
    source: RiskSource = "portfolio"
    symbol: str = Field(..., min_length=1, max_length=10)
    planned_amount_yuan: float = Field(..., gt=0.0)
    risk_budget_pct: float = Field(default=1.0, gt=0.0, le=20.0)
    atr_multiplier: float = Field(default=2.0, gt=0.0, le=10.0)


class WhatIfViolationOut(BaseModel):
    rule_key: str
    severity: Literal["crit", "warn"]
    detail: str


class WhatIfOut(BaseModel):
    symbol: str
    name: str | None = None
    sector: str | None = None
    latest_price: float | None = None
    atr_20: float | None = None
    atr_pct: float | None = None
    stop_distance_pct: float
    suggested_amount_yuan: float
    suggested_shares: int
    planned_amount_yuan: float
    planned_shares: int
    planned_weight_pct: float
    pre_var_95_pct: float | None = None
    post_var_95_pct: float | None = None
    incremental_var_95_pct: float | None = None
    pre_beta: float | None = None
    post_beta: float | None = None
    post_sector_weight_pct: float
    max_corr_with_holdings: float | None = None
    max_corr_symbol: str | None = None
    passed: bool
    violations: list[WhatIfViolationOut] = Field(default_factory=list)


class StressPositionImpactOut(BaseModel):
    symbol: str
    name: str | None = None
    sector: str | None = None
    shock_pct: float
    loss_yuan: float
    stop_triggered: bool


class StressScenarioOut(BaseModel):
    key: str
    name: str
    description: str
    index_shock_pct: float
    estimated_loss_yuan: float
    estimated_loss_pct: float
    post_shock_nav: float
    post_shock_drawdown_pct: float
    stops_triggered_count: int
    worst_positions: list[StressPositionImpactOut]
    cro_advice: str


class StressTestOut(BaseModel):
    as_of: date | None = None
    effective_source: EffectiveSource
    scenarios: list[StressScenarioOut]


class CustomStressIn(BaseModel):
    source: RiskSource = "portfolio"
    index_shock_pct: float = Field(..., ge=-30.0, le=-1.0)


class SystemicSentimentOut(BaseModel):
    trade_date: date | None = None
    zt_count: int | None = None
    dt_count: int | None = None
    broken_rate: float | None = None
    max_streak: int | None = None
    up_down_ratio: float | None = None
    median_pct: float | None = None


class SystemicLiquidityOut(BaseModel):
    trade_date: date | None = None
    total_amount_yi: float | None = None
    northbound_net_yi: float | None = None
    hs300_close: float | None = None
    hs300_pct_chg: float | None = None


class BlackSwanEventOut(BaseModel):
    event_id: str
    title: str
    category: str
    severity: Severity
    published_at: datetime | None = None
    summary: str | None = None


class PlaybookOut(BaseModel):
    key: str
    title: str
    trigger_condition: str
    target_position_pct: str
    actions: list[str]
    is_recommended: bool = False


class SystemicRiskOut(BaseModel):
    as_of: date | None = None
    regime: RiskMarketRegimeOut
    sentiment: SystemicSentimentOut
    liquidity: SystemicLiquidityOut
    black_swan_events: list[BlackSwanEventOut]
    recommended_playbook_key: str
    playbooks: list[PlaybookOut]


class RiskAuditLogOut(OrmModel):
    id: int
    user_id: str
    portfolio_id: str | None = None
    symbol: str | None = None
    rule_key: str
    rule_label: str
    severity: Severity
    breach_detail: str
    action: AuditAction
    reason: str | None = None
    trigger_price: float | None = None
    trigger_date: date
    created_at: datetime


class RiskAuditSummaryOut(BaseModel):
    items: list[RiskAuditLogOut]
    total_overrides_90d: int
    total_executed_90d: int
    total_override_cost_yuan: float


class RiskAuditCreateIn(BaseModel):
    symbol: str | None = Field(default=None, max_length=16)
    rule_key: str = Field(..., min_length=1, max_length=48)
    rule_label: str = Field(..., min_length=1, max_length=64)
    severity: Severity
    breach_detail: str = Field(..., min_length=1, max_length=2000)
    action: AuditAction
    reason: str | None = Field(default=None, max_length=2000)
    trigger_price: float | None = Field(default=None, gt=0.0)

    @model_validator(mode="after")
    def _validate_override_reason(self) -> RiskAuditCreateIn:
        if self.action == "overridden" and (self.reason is None or not self.reason.strip()):
            raise ValueError("选择覆盖(overridden)风控规则时必须填写原因(reason)")
        return self
