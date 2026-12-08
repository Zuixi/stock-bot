"""Shenwan 3-level industry drilldown response schemas."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.common import AsOfQualityBase, OhlcOpt


class _SwNode(BaseModel):
    code: str
    name: str
    level: int


class KlineMedianOut(OhlcOpt):
    quoted_count: int = 0


class Scd2CoverageOut(BaseModel):
    last_run_as_of: date | None = None
    last_run_status: str | None = None
    fully_ingested: bool = False
    index_codes: int = 0
    rows_inserted: int = 0
    rows_updated: int = 0
    zero_row_indices: int = 0
    detail: str | None = None

    @property
    def healthy(self) -> bool:
        return self.last_run_status == "ok" and self.fully_ingested


class MarketIndustryQuoteOut(_SwNode):
    parent_code: str | None = None
    member_count: int
    quoted_count: int
    up_count: int
    down_count: int
    member_source: Literal["level", "rollup"] = "level"
    member_source_note: str | None = None
    kline_median: KlineMedianOut
    pct_chg_weighted: float | None = None
    pct_chg_covered: int = 0
    turnover_rate_weighted: float | None = None
    turnover_rate_covered: int = 0
    volume: float | None = None
    volume_covered: int = 0
    volume_ratio_weighted: float | None = None
    volume_ratio_covered: int = 0
    amplitude: float | None = None
    amplitude_covered: int = 0
    amount: float | None = None
    amount_covered: int = 0


class MarketIndustryLevelItemOut(_SwNode):
    stock_count: int
    metrics: MarketIndustryQuoteOut | None = None


class _SwAsOfMeta(AsOfQualityBase):
    as_of_reason: str | None = None
    scd2_as_of: date | None = None
    scd2_available: bool = False
    scd2_note: str | None = None
    scd2_coverage: Scd2CoverageOut = Scd2CoverageOut()


class MarketIndustryLevelOut(_SwAsOfMeta):
    level: int
    parent: MarketIndustryLevelItemOut | None = None
    items: list[MarketIndustryLevelItemOut]


class MarketIndustryMemberOut(OhlcOpt):
    symbol: str
    stock_code: str
    name: str | None = None
    effective_from: date
    effective_to: date | None = None
    quoted: bool = False
    pct_chg: float | None = None
    turnover_rate: float | None = None
    volume: float | None = None
    volume_ratio: float | None = None
    amplitude: float | None = None
    amount: float | None = None


class MarketIndustryMembersOut(_SwAsOfMeta):
    chain: list[MarketIndustryLevelItemOut] = []
    metrics: MarketIndustryQuoteOut | None = None
    items: list[MarketIndustryMemberOut] = []
