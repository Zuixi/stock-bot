"""Pydantic schemas for the sentiment workbench (analytics, sectors, and stocks)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class ClockTrailPointOut(BaseModel):
    period: date
    value: float
    momentum_20d: float | None = None


class SentimentPillarOut(BaseModel):
    key: str
    label: str
    weight: float
    effective_weight: float
    score: float | None = None
    contribution: float | None = None
    participating_count: int
    total_count: int
    metric_keys: list[str]


class ExtremeSignalOut(BaseModel):
    scope: Literal["market", "sector", "stock"]
    key: str
    label: str
    value: float
    percentile: float
    direction: Literal["extreme_hot", "extreme_cold"]
    as_of: date | None = None
    detail: str


class TurningPointOut(BaseModel):
    scope: Literal["market", "sector", "stock"]
    key: str
    label: str
    pattern: str
    tone: Literal["warming", "cooling", "hot", "cold"]
    as_of: date | None = None
    detail: str


class BacktestEventOut(BaseModel):
    trigger_date: date
    reading: str
    forward_return_pct: float | None = None


class BacktestHorizonOut(BaseModel):
    horizon_days: int
    sample_count: int
    win_rate: float | None = None
    median_return_pct: float | None = None
    mean_return_pct: float | None = None
    p05_return_pct: float | None = None
    p95_return_pct: float | None = None
    payoff_ratio: float | None = None
    bins: list[int] = Field(default_factory=list)
    bin_labels: list[str] = Field(default_factory=list)
    recent_events: list[BacktestEventOut] = Field(default_factory=list)


class BacktestScenarioOut(BaseModel):
    key: str
    label: str
    description: str
    horizons: list[BacktestHorizonOut] = Field(default_factory=list)


class LeadingIndicatorOut(BaseModel):
    metric_key: str
    label: str
    group: str
    direction: int
    ic_5d: float | None = None
    ic_10d: float | None = None
    ic_20d: float | None = None
    sample_count: int
    lead_tag: str


class BenchmarkPointOut(BaseModel):
    period: date
    close: float | None = None


class SentimentAnalyticsOut(BaseModel):
    as_of: date | None = None
    caliber_version: str | None = None
    benchmark_code: str
    benchmark_name: str
    delta_5d: float | None = None
    delta_20d: float | None = None
    dispersion: float | None = None
    clock_trail: list[ClockTrailPointOut] = Field(default_factory=list)
    pillars: list[SentimentPillarOut] = Field(default_factory=list)
    extremes: list[ExtremeSignalOut] = Field(default_factory=list)
    turning_points: list[TurningPointOut] = Field(default_factory=list)
    backtests: list[BacktestScenarioOut] = Field(default_factory=list)
    leading_indicators: list[LeadingIndicatorOut] = Field(default_factory=list)
    benchmark_series: list[BenchmarkPointOut] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class SectorSentimentItemOut(BaseModel):
    industry_code: str
    industry_name: str
    as_of: date | None = None
    member_count: int
    score: float | None = None
    amount_share_pct: float | None = None
    amount_share_pctile: float | None = None
    advance_ratio: float | None = None
    above_ma20_ratio: float | None = None
    avg_turnover_rate: float | None = None
    pct_chg_avg: float | None = None
    pe_ttm_median: float | None = None
    regime_tag: str
    turning_signal: str | None = None


class SectorSentimentListOut(BaseModel):
    as_of: date | None = None
    window_days: int
    top5_concentration_pct: float | None = None
    items: list[SectorSentimentItemOut] = Field(default_factory=list)


class SectorSentimentPointOut(BaseModel):
    trade_date: date
    score: float | None = None
    amount_share_pct: float | None = None
    advance_ratio: float | None = None
    above_ma20_ratio: float | None = None
    avg_turnover_rate: float | None = None
    pct_chg_avg: float | None = None


class SectorStockSignalOut(BaseModel):
    symbol: str
    name: str
    score: float | None = None
    pct_chg: float | None = None
    turnover_rate: float | None = None
    volume_ratio: float | None = None
    turning_signal: str | None = None


class SectorSentimentDetailOut(BaseModel):
    summary: SectorSentimentItemOut
    series: list[SectorSentimentPointOut] = Field(default_factory=list)
    top_stocks: list[SectorStockSignalOut] = Field(default_factory=list)


class StockSentimentPointOut(BaseModel):
    trade_date: date
    score: float | None = None
    close: float | None = None
    pct_chg: float | None = None
    turnover_rate: float | None = None
    volume_ratio: float | None = None
    amount: float | None = None


class TripleAlignmentOut(BaseModel):
    market_score: float | None = None
    sector_code: str | None = None
    sector_name: str | None = None
    sector_score: float | None = None
    stock_score: float | None = None
    vs_sector_spread: float | None = None
    summary: str


class StockSentimentDetailOut(BaseModel):
    symbol: str
    name: str
    as_of: date | None = None
    score: float | None = None
    regime_tag: str
    turnover_rate: float | None = None
    turnover_pctile: float | None = None
    volume_ratio: float | None = None
    pe_ttm: float | None = None
    pe_pctile: float | None = None
    pct_chg_20d: float | None = None
    turning_signal: str | None = None
    triple: TripleAlignmentOut
    series: list[StockSentimentPointOut] = Field(default_factory=list)
