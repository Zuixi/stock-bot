"""Industry research workbench schemas."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import OhlcOpt, SymbolName


class _PitMeta(BaseModel):
    as_of: date | None = None
    as_of_source: str | None = None
    published_at: datetime | None = None
    caliber_version: str | None = None
    missing_reason: str | None = None
    coverage: float | None = None


class _MetricMetaBase(BaseModel):
    metric_key: str
    name: str
    unit: str | None = None
    tier: str = "manual"
    source: str | None = None
    caliber_version_registered: str | None = None


class MetricDelta(BaseModel):
    pct: float | None
    direction: str
    label: str = "环比"


class MetricLatestOut(_PitMeta, _MetricMetaBase):
    value: float | None = None
    freq: str | None = None
    period: date | None = None
    scope_key: str | None = None
    delta: MetricDelta | None = None
    warn: str | None = None
    warn_severity: str | None = None
    spark: list[float] | None = None
    description: str = ""


class ReferenceOut(BaseModel):
    label: str
    value: float
    note: str | None = None
    effective_from: date


class TrendSeriesOut(BaseModel):
    periods: list[date]
    series: dict[str, list[float | None]]
    reference: ReferenceOut | None = None


class PhaseOut(BaseModel):
    key: str
    label: str
    desc: str
    active: bool = False


class PositionSliceOut(BaseModel):
    name: str
    role: str
    desc: str
    pct: int
    color: str


class CycleOut(BaseModel):
    phase: str
    phase_index: int
    phases: list[PhaseOut]
    reasons: list[str]
    basis: dict


class SignalOut(BaseModel):
    signal_type: str
    phase: str | None = None
    effective_date: date
    reason: str | None = None
    positions: list[PositionSliceOut] = []


class IndustryBriefOut(BaseModel):
    key: str
    name: str
    description: str
    sw_l3_codes: list[str]


class DashboardOut(BaseModel):
    industry: IndustryBriefOut
    as_of: date
    data_source: str = "mock"
    strip: list[MetricLatestOut]
    quick_view: list[MetricLatestOut]
    trends: dict[str, TrendSeriesOut]
    cycle: CycleOut
    signal: SignalOut
    signal_history: list[SignalOut]


class IndustrySummaryOut(IndustryBriefOut):
    metric_total: int
    metric_with_data: int
    coverage: dict[str, bool]
    last_period: date | None = None
    phase: str | None = None
    signal_type: str | None = None
    signal_date: date | None = None


class MetricHistoryPointOut(_PitMeta):
    period: date
    value: float | None
    source: str
    freq: str


class MetricHistoryOut(BaseModel):
    metric_key: str
    name: str
    unit: str | None
    freq: str
    tier: str
    points: list[MetricHistoryPointOut]


class MetricSeriesOut(_MetricMetaBase):
    scope_key: str
    freq: str
    source_mismatch: bool = False
    caliber_version: str | None = None
    range: str
    period_from: date | None = None
    limit: int
    truncated: bool = False
    points: list[MetricHistoryPointOut] = []


class MetricBatchItem(BaseModel):
    metric_key: str
    period: date
    value: float
    source: str = "manual"
    freq: str | None = None
    unit: str | None = None
    stock_id: int | None = Field(default=None, ge=1)
    published_at: datetime | None = None
    caliber_version: str | None = None

    @field_validator("published_at")
    @classmethod
    def _published_at_must_be_aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("published_at 必须带时区（如 2026-10-09T00:30:00+08:00）")
        return v


class MetricBatchRequest(BaseModel):
    items: list[MetricBatchItem] = Field(min_length=1, max_length=5000)
    recompute_derived: bool = False


class MetricBatchResponse(BaseModel):
    upserted: int
    derived_upserted: int = 0
    skipped_unknown_metric: list[str] = []
    skipped_invalid_source: list[str] = []


class CompanyColumnOut(BaseModel):
    key: str
    label: str
    unit: str | None = None
    numeric: bool = True
    tier: str | None = None


class CompanyRowOut(SymbolName):
    latest_price: float | None = None
    total_mv_yi: float | None = None
    pe_ttm: float | None = None
    pb: float | None = None
    has_company_data: bool = False
    metrics: dict[str, float | None] = {}


class IndustryCompaniesOut(BaseModel):
    industry: IndustryBriefOut
    columns: list[CompanyColumnOut]
    rows: list[CompanyRowOut]


class SecurityDailyPointOut(OhlcOpt):
    trade_date: date
    pre_close: float | None = None
    volume: float | None = None
    amount: float | None = None


class SecuritySeriesOut(BaseModel):
    ts_code: str
    name: str | None = None
    latest: SecurityDailyPointOut | None = None
    change_pct: float | None = None
    series: list[SecurityDailyPointOut] = []


class IndustrySecuritiesOut(BaseModel):
    type: str
    codes: list[SecuritySeriesOut]


class KnowledgeOrgOut(BaseModel):
    name: str
    group: str
    tier: str
    desc: str = ""
    urls: list[str] = []


class KnowledgePrincipleOut(BaseModel):
    title: str
    items: list[str]


class IndustryKnowledgeOut(BaseModel):
    org: list[KnowledgeOrgOut] = []
    principle: KnowledgePrincipleOut | None = None
    mindmap: dict | None = None
