"""Pydantic v2 request and response schemas for /api/v1/risk."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import OrmModel

Severity = Literal["crit", "warn", "info"]
BreachSeverity = Literal["crit", "warn"]
TierLevel = Literal["normal", "warn", "defense", "halt"]
StopSource = Literal["fixed", "atr", "ma20", "custom"]
RiskSource = Literal["portfolio", "watchlist"]
EffectiveSource = Literal["portfolio", "watchlist", "empty"]
PlaybookKey = Literal["normal", "retreat", "crisis"]


class DrawdownTierSchema(BaseModel):
    level: TierLevel
    label: str
    min_dd: float
    max_dd: float
    max_pos_pct: float = Field(..., ge=0.0, le=100.0)
    single_cap_pct: float = Field(..., ge=0.0, le=100.0)
    atr_mult_override: float | None = Field(default=None, gt=0.0, le=10.0)
    desc: str = ""


class RiskRuleConfigOut(BaseModel):
    id: str | None = None
    max_single_position_pct: float = 20.0
    max_sector_pct: float = 30.0
    dd_warn_pct: float = 5.0
    dd_defense_pct: float = 8.0
    dd_halt_pct: float = 12.0
    default_fixed_stop_pct: float = 8.0
    default_atr_multiplier: float = 2.0
    corr_warn_threshold: float = 0.7
    min_dtl_days_warn: float = 3.0
    vol_budget_pct: float = 28.0
    enforce_hard_block: bool = True
    enable_unlock_alert: bool = True
    enable_regulatory_alert: bool = True
    updated_at: datetime | None = None


class RiskRuleConfigUpdateIn(BaseModel):
    max_single_position_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    max_sector_pct: float | None = Field(default=None, gt=0.0, le=100.0)
    dd_warn_pct: float | None = Field(default=None, gt=0.0, le=50.0)
    dd_defense_pct: float | None = Field(default=None, gt=0.0, le=60.0)
    dd_halt_pct: float | None = Field(default=None, gt=0.0, le=90.0)
    default_fixed_stop_pct: float | None = Field(default=None, gt=0.0, le=50.0)
    default_atr_multiplier: float | None = Field(default=None, gt=0.0, le=10.0)
    corr_warn_threshold: float | None = Field(default=None, gt=0.0, le=1.0)
    min_dtl_days_warn: float | None = Field(default=None, gt=0.0, le=30.0)
    vol_budget_pct: float | None = Field(default=None, gt=0.0, le=200.0)
    enforce_hard_block: bool | None = None
    enable_unlock_alert: bool | None = None
    enable_regulatory_alert: bool | None = None


class RiskPositionRecordOut(OrmModel):
    id: str
    symbol: str
    name: str | None = None
    shares: float
    cost_price: float
    fixed_stop_pct: float = 8.0
    atr_multiplier: float = 2.0
    custom_stop_price: float | None = None
    notes: str | None = None
    updated_at: datetime | None = None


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
    total_nav: float
    market_value: float
    cash: float
    position_pct: float
    peak_nav: float
    current_drawdown_pct: float
    recovery_needed_pct: float
    position_count: int


class RiskGlidepathOut(BaseModel):
    current_tier: TierLevel
    current_tier_label: str
    max_position_pct: float
    single_cap_pct: float
    overweight_pct: float
    tiers: list[DrawdownTierSchema]


class RiskKpisOut(BaseModel):
    risk_budget_used_pct: float | None = None
    annualized_vol_pct: float | None = None
    vol_budget_pct: float
    var_95_yuan: float | None = None
    var_95_pct: float | None = None
    cvar_95_yuan: float | None = None
    cvar_95_pct: float | None = None
    var_99_yuan: float | None = None
    var_99_pct: float | None = None
    portfolio_beta: float | None = None
    effective_n: float | None = None
    weighted_dtl_days: float | None = None
    override_count_90d: int = 0
    override_cost_90d_yuan: float = 0.0
    insufficient_history: bool = False
    missing_reason: str | None = None


class RiskMarketRegimeOut(BaseModel):
    state: str | None = None
    since: date | None = None
    streak_days: int | None = None
    sentiment_pctile: float | None = None
    available: bool = False


class RiskBreachOut(BaseModel):
    id: str
    rule_key: str
    rule_label: str
    severity: BreachSeverity
    symbol: str | None = None
    name: str | None = None
    detail: str
    suggestion: str
    trigger_price: float | None = None
    resolved_action: str | None = None


class UnderwaterPointOut(BaseModel):
    trade_date: date
    nav_index: float
    drawdown_pct: float


class RedFlagOut(BaseModel):
    level: Literal["crit", "warn", "safe"]
    code: str
    label: str


class RiskPositionAnalyticsOut(BaseModel):
    symbol: str
    name: str
    exchange: str | None = None
    sw_l1: str | None = None
    shares: float
    cost_price: float
    latest_price: float | None = None
    market_value: float
    pnl_yuan: float | None = None
    pnl_pct: float | None = None
    weight_pct: float
    cap_pct: float
    atr_20: float | None = None
    atr_pct: float | None = None
    ma20: float | None = None
    fixed_stop_pct: float
    atr_multiplier: float
    fixed_stop_price: float
    atr_stop_price: float | None = None
    tech_stop_price: float | None = None
    custom_stop_price: float | None = None
    effective_stop_price: float
    stop_source: StopSource
    stop_buffer_pct: float | None = None
    max_stop_loss_yuan: float | None = None
    mcr_pct: float | None = None
    beta: float | None = None
    dtl_days: float | None = None
    sample_days: int
    red_flags: list[RedFlagOut] = Field(default_factory=list)


class SectorExposureOut(BaseModel):
    sector: str
    weight_pct: float
    cap_pct: float
    breached: bool
    symbols: list[str]


class HighCorrPairOut(BaseModel):
    a: str
    a_name: str
    b: str
    b_name: str
    corr: float


class CorrelationMatrixOut(BaseModel):
    symbols: list[str]
    names: list[str]
    matrix: list[list[float | None]]
    high_corr_pairs: list[HighCorrPairOut]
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


class WhatIfCheckOut(BaseModel):
    key: str
    label: str
    status: Literal["pass", "warn", "block"]
    detail: str


class WhatIfOut(BaseModel):
    symbol: str
    name: str | None = None
    latest_price: float | None = None
    planned_amount_yuan: float
    planned_shares: int | None = None
    atr_20: float | None = None
    atr_stop_price: float | None = None
    atr_suggested_amount_yuan: float | None = None
    atr_suggested_shares: int | None = None
    risk_per_share: float | None = None
    planned_risk_yuan: float | None = None
    risk_budget_yuan: float
    pre_weight_pct: float
    post_weight_pct: float
    single_cap_pct: float
    sector: str | None = None
    pre_sector_pct: float
    post_sector_pct: float
    sector_cap_pct: float
    pre_var_95_yuan: float | None = None
    post_var_95_yuan: float | None = None
    var_delta_yuan: float | None = None
    max_corr_symbol: str | None = None
    max_corr_name: str | None = None
    max_corr_value: float | None = None
    verdict: Literal["pass", "warn", "block"]
    checks: list[WhatIfCheckOut] = Field(default_factory=list)
    missing_reason: str | None = None


class StressPositionImpactOut(BaseModel):
    symbol: str
    name: str
    beta: float | None = None
    shock_pct: float
    pnl_yuan: float


class StressScenarioOut(BaseModel):
    key: str
    name: str
    description: str
    index_shock_pct: float
    estimated_pnl_yuan: float
    estimated_pnl_pct: float
    post_nav: float
    post_drawdown_pct: float
    post_tier: TierLevel | None = None
    post_tier_label: str | None = None
    top_impacts: list[StressPositionImpactOut]


class StressTestOut(BaseModel):
    as_of: date | None = None
    source: str
    total_nav: float
    scenarios: list[StressScenarioOut]
    unavailable_notes: list[str] = Field(default_factory=list)


class CustomStressIn(BaseModel):
    source: RiskSource = "portfolio"
    index_shock_pct: float = Field(..., ge=-30.0, le=-1.0)


class SystemicMarketRegimeOut(BaseModel):
    state: str | None = None
    label: str | None = None
    since: date | None = None
    streak_days: int | None = None
    available: bool = False


class SystemicSentimentOut(BaseModel):
    percentile: float | None = None
    state: str | None = None
    available: bool = False


class SystemicLiquidityOut(BaseModel):
    turnover_yi: float | None = None
    turnover_pctile: float | None = None
    limit_down_count: int | None = None
    limit_up_count: int | None = None
    broken_rate: float | None = None
    available: bool = False


class BlackSwanEventOut(BaseModel):
    id: str
    date: str
    severity: Severity
    title: str
    symbol: str | None = None
    name: str | None = None
    detail: str
    category: str


class PlaybookChecklistItemOut(BaseModel):
    id: str
    label: str
    action: str
    priority: Literal["high", "medium", "low"]


class PlaybookOut(BaseModel):
    key: PlaybookKey
    title: str
    subtitle: str
    trigger_desc: str
    max_position_pct: float
    checklist: list[PlaybookChecklistItemOut]


class SystemicRiskOut(BaseModel):
    as_of: date | None = None
    market_regime: SystemicMarketRegimeOut
    sentiment: SystemicSentimentOut
    liquidity: SystemicLiquidityOut
    black_swan_events: list[BlackSwanEventOut]
    recommended_playbook_key: PlaybookKey
    playbooks: list[PlaybookOut]


class RiskAuditLogOut(OrmModel):
    id: str
    created_at: datetime
    rule_key: str
    rule_label: str
    symbol: str | None = None
    name: str | None = None
    action: Literal["execute", "override"]
    reason: str | None = None
    trigger_price: float | None = None
    price_5d: float | None = None
    price_10d: float | None = None
    impact_5d_yuan: float | None = None
    impact_10d_yuan: float | None = None
    override_cost_yuan: float | None = None


class RiskAuditSummaryOut(BaseModel):
    window_days: int = 90
    override_count_90d: int
    executed_count_90d: int
    override_cost_90d_yuan: float
    logs: list[RiskAuditLogOut]


class RiskAuditCreateIn(BaseModel):
    rule_key: str = Field(..., min_length=1, max_length=48)
    rule_label: str = Field(..., min_length=1, max_length=64)
    symbol: str | None = Field(default=None, max_length=16)
    action: Literal["execute", "override", "executed", "overridden"]
    reason: str | None = Field(default=None, max_length=2000)
    trigger_price: float | None = Field(default=None, gt=0.0)
    severity: Severity = "warn"
    breach_detail: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def _validate_override_reason(self) -> RiskAuditCreateIn:
        if self.action in ("override", "overridden") and (
            self.reason is None or not self.reason.strip()
        ):
            raise ValueError("选择覆盖(override)风控规则时必须填写原因(reason)")
        return self
