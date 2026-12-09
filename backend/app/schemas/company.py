"""Response schemas for company-level investment research aggregation APIs."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.stock import SwChainNode

RedFlagLevel = Literal["high", "medium", "pass"]
StatementBasis = Literal["q", "ttm", "fy", "ytd"]


class RedFlagItemOut(BaseModel):
    key: str
    group: Literal["财务法务", "交易治理"]
    level: RedFlagLevel
    title: str
    value_text: str
    threshold_text: str
    detail: str
    source: str


class EnterpriseValueOut(BaseModel):
    market_cap_yi: float | None = None
    cash_yi: float | None = None
    short_debt_yi: float | None = None
    long_debt_yi: float | None = None
    interest_debt_yi: float | None = None
    minority_interest_yi: float | None = None
    net_debt_yi: float | None = None
    ev_yi: float | None = None
    ev_to_ebitda: float | None = None
    cash_to_short_debt: float | None = None
    interest_debt_ratio: float | None = None
    free_float_pct: float | None = None
    total_share_yi: float | None = None
    float_share_yi: float | None = None
    free_share_yi: float | None = None
    dv_ratio: float | None = None
    buyback_12m_yi: float | None = None
    buyback_yield_pct: float | None = None
    total_shareholder_yield_pct: float | None = None


class DupontPointOut(BaseModel):
    period: str
    roe: float | None = None
    net_margin: float | None = None
    asset_turnover: float | None = None
    equity_multiplier: float | None = None


class EarningsQualityOut(BaseModel):
    period: str | None = None
    ocf_to_net_profit: float | None = None
    cash_to_revenue: float | None = None
    deduct_to_net_profit: float | None = None
    ocf_yi: float | None = None
    approx_fcf_yi: float | None = None
    n_income_attr_p_yi: float | None = None
    deduct_n_income_yi: float | None = None


class BusinessProfileOut(BaseModel):
    period: str | None = None
    fix_asset_ratio: float | None = None
    intan_asset_ratio: float | None = None
    ar_to_revenue: float | None = None
    inv_to_revenue: float | None = None
    rd_to_revenue: float | None = None
    capex_to_ocf: float | None = None


class PeerMetricOut(BaseModel):
    symbol: str
    exchange: str
    name: str
    is_self: bool = False
    latest_price: float | None = None
    change_percent: float | None = None
    market_cap_yi: float | None = None
    ev_yi: float | None = None
    pe_ttm: float | None = None
    pb: float | None = None
    ps_ttm: float | None = None
    roe: float | None = None
    gross_margin: float | None = None
    net_margin: float | None = None
    revenue_yoy: float | None = None
    profit_yoy: float | None = None
    ocf_to_net_profit: float | None = None


class PeerBenchmarksOut(BaseModel):
    industry_code: str | None = None
    industry_name: str | None = None
    peer_count: int = 0
    median_pe_ttm: float | None = None
    median_pb: float | None = None
    median_roe: float | None = None
    median_gross_margin: float | None = None
    median_net_margin: float | None = None
    median_revenue_yoy: float | None = None
    median_profit_yoy: float | None = None
    pe_premium_pct: float | None = None
    pb_premium_pct: float | None = None
    peers: list[PeerMetricOut] = Field(default_factory=list)


class IndustryKpiItemOut(BaseModel):
    industry_key: str
    metric_key: str
    label: str
    value: float | None = None
    unit: str | None = None
    period: date | None = None
    source: str | None = None
    source_tier: str | None = None


class MarginHistoryPointOut(BaseModel):
    period: str
    self_gross_margin: float | None = None
    peer_median_gross_margin: float | None = None


class UpcomingFloatOut(BaseModel):
    float_date: date
    float_share: float | None = None
    float_ratio: float | None = None
    holder_name: str | None = None
    share_type: str | None = None


class MainBusinessItemOut(BaseModel):
    bz_item: str
    bz_sales_yi: float | None = None
    bz_profit_yi: float | None = None
    bz_cost_yi: float | None = None
    revenue_share_pct: float | None = None
    gross_margin_pct: float | None = None


class ExecutiveItemOut(BaseModel):
    name: str
    title: str
    lev: str | None = None
    gender: str | None = None
    edu: str | None = None
    begin_date: date | None = None
    end_date: date | None = None
    reward_wan: float | None = None
    hold_vol_wan: float | None = None


class DividendItemOut(BaseModel):
    end_date: date
    ann_date: date | None = None
    div_proc: str
    cash_div_tax: float | None = None
    cash_div: float | None = None
    stk_div: float | None = None
    ex_date: date | None = None
    pay_date: date | None = None


class TopHolderItemOut(BaseModel):
    holder_name: str
    holder_type: str | None = None
    hold_amount_wan: float | None = None
    hold_ratio: float | None = None
    hold_float_ratio: float | None = None
    hold_change_wan: float | None = None


class HolderNumberPointOut(BaseModel):
    end_date: date
    holder_num: int


class HolderTradeItemOut(BaseModel):
    ann_date: date
    holder_name: str
    holder_type: str | None = None
    in_de: str
    change_vol_wan: float | None = None
    change_ratio: float | None = None
    after_ratio: float | None = None
    avg_price: float | None = None


class PledgeStatItemOut(BaseModel):
    end_date: date
    pledge_count: int | None = None
    unrest_pledge_wan: float | None = None
    rest_pledge_wan: float | None = None
    total_share_wan: float | None = None
    pledge_ratio: float | None = None


class AuditOpinionItemOut(BaseModel):
    end_date: date
    ann_date: date | None = None
    audit_result: str
    audit_fees_wan: float | None = None
    audit_agency: str | None = None
    audit_sign: str | None = None


class EarningsEventItemOut(BaseModel):
    event_kind: str
    end_date: date
    ann_date: date
    event_type: str | None = None
    p_change_min: float | None = None
    p_change_max: float | None = None
    net_profit_min_yi: float | None = None
    net_profit_max_yi: float | None = None
    revenue_yi: float | None = None
    eps: float | None = None
    summary: str | None = None


class CompanyDossierOut(BaseModel):
    synced_at: datetime | None = None
    status: str | None = None
    goodwill_yi: float | None = None
    goodwill_period: date | None = None
    main_business_period: date | None = None
    main_business_products: list[MainBusinessItemOut] = Field(default_factory=list)
    main_business_regions: list[MainBusinessItemOut] = Field(default_factory=list)
    executives: list[ExecutiveItemOut] = Field(default_factory=list)
    dividends: list[DividendItemOut] = Field(default_factory=list)
    holder_trades: list[HolderTradeItemOut] = Field(default_factory=list)
    top10_period: date | None = None
    top10_holders: list[TopHolderItemOut] = Field(default_factory=list)
    top10_floatholders: list[TopHolderItemOut] = Field(default_factory=list)
    holder_numbers: list[HolderNumberPointOut] = Field(default_factory=list)
    pledge_latest: PledgeStatItemOut | None = None
    pledge_history: list[PledgeStatItemOut] = Field(default_factory=list)
    audits: list[AuditOpinionItemOut] = Field(default_factory=list)
    earnings_events: list[EarningsEventItemOut] = Field(default_factory=list)


class CompanyAnalysisOut(BaseModel):
    exchange: str
    symbol: str
    name: str
    as_of: datetime | None = None
    latest_period: date | None = None
    eps_ttm: float | None = None
    sw_chain: list[SwChainNode] = Field(default_factory=list)
    enterprise_value: EnterpriseValueOut = Field(default_factory=EnterpriseValueOut)
    red_flags: list[RedFlagItemOut] = Field(default_factory=list)
    red_flag_high_count: int = 0
    red_flag_medium_count: int = 0
    dupont: list[DupontPointOut] = Field(default_factory=list)
    earnings_quality: EarningsQualityOut = Field(default_factory=EarningsQualityOut)
    business_profile: BusinessProfileOut = Field(default_factory=BusinessProfileOut)
    peers: PeerBenchmarksOut = Field(default_factory=PeerBenchmarksOut)
    industry_workbench_key: str | None = None
    industry_workbench_name: str | None = None
    industry_kpis: list[IndustryKpiItemOut] = Field(default_factory=list)
    gm_history: list[MarginHistoryPointOut] = Field(default_factory=list)
    upcoming_floats: list[UpcomingFloatOut] = Field(default_factory=list)
    upcoming_floats_90d_ratio: float | None = None
    block_trade_90d_count: int = 0
    block_trade_90d_amount_yi: float | None = None
    block_trade_90d_discount_pct: float | None = None
    repurchase_5y_yi: float | None = None
    revision_periods: list[date] = Field(default_factory=list)
    dossier: CompanyDossierOut = Field(default_factory=CompanyDossierOut)


class StatementPeriodColOut(BaseModel):
    period: date
    label: str
    report_type: str | None = None
    ann_date: date | None = None
    revision_count: int = 0


class StatementRowOut(BaseModel):
    key: str
    label: str
    is_money: bool = True
    is_bold: bool = False
    is_common_base: bool = False
    values: list[float | None] = Field(default_factory=list)


class CompanyStatementsMatrixOut(BaseModel):
    exchange: str
    symbol: str
    name: str
    basis: StatementBasis
    periods: list[StatementPeriodColOut] = Field(default_factory=list)
    income: list[StatementRowOut] = Field(default_factory=list)
    balance: list[StatementRowOut] = Field(default_factory=list)
    cashflow: list[StatementRowOut] = Field(default_factory=list)


class CompanyScreenerItemOut(BaseModel):
    exchange: str
    symbol: str
    name: str
    sw_l1: str | None = None
    sw_l2: str | None = None
    sw_l3: str | None = None
    latest_price: float | None = None
    change_percent: float | None = None
    market_cap_yi: float | None = None
    pe_ttm: float | None = None
    pb: float | None = None
    dv_ratio: float | None = None
    roe: float | None = None
    revenue_yoy: float | None = None
    profit_yoy: float | None = None
    ocf_to_net_profit: float | None = None
    debt_to_asset: float | None = None
    red_flag_high_count: int = 0
    red_flag_medium_count: int = 0
    upcoming_float_90d_ratio: float | None = None
    industry_workbench_key: str | None = None


class CompanyScreenerResponseOut(BaseModel):
    items: list[CompanyScreenerItemOut] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 30
    sw_l1_options: list[str] = Field(default_factory=list)
    as_of: date | None = None


class CompanyCompareResponseOut(BaseModel):
    items: list[PeerMetricOut] = Field(default_factory=list)
    as_of: date | None = None
