"""A-share 7 ranking boards response schemas."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import OrmModel, RankingHeaderOut, StockRankBase

RankingBoardKey = Literal[
    "market_cap",
    "dividend_yield",
    "monthly_gain",
    "monthly_loss",
    "half_year_profit",
    "annual_profit",
    "roe",
]
RankingBoardCategory = Literal["valuation", "price", "financial"]
RankingBoardSource = Literal["daily_basic", "daily_quotes_window", "financial_statement"]


class FinancialReportRefOut(OrmModel):
    end_date: date
    report_type: str
    ann_date: date
    ann_date_source: Literal["f_ann_date", "ann_date"]


class RankingBoardItemOut(StockRankBase):
    rank: int
    dv_ratio: float | None = None
    monthly_pct_chg: float | None = None
    n_income: float | None = None
    n_income_attr_p: float | None = None
    roe: float | None = None
    is_st: bool = False
    is_new_stock: bool = False
    financial_report: FinancialReportRefOut | None = None


class RankingCaliberOut(BaseModel):
    trade_date: date
    financial_period: str
    sample_scope: str


class RankingBoardResponseOut(RankingHeaderOut):
    key: RankingBoardKey
    label: str
    category: RankingBoardCategory
    source: RankingBoardSource
    sort_direction: Literal["DESC", "ASC"]
    metric_unit: str
    limit: int
    returned_rows: int
    eligible_rows: int
    truncated_ties: bool = False
    notes: list[str] = Field(default_factory=list)
    caliber: RankingCaliberOut
    items: list[RankingBoardItemOut]
