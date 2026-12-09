"""Task request/response schemas."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import OrmModel


class _OptDateRange(BaseModel):
    start_date: str | None = None
    end_date: str | None = None


class TaskOut(OrmModel):
    id: uuid.UUID
    type: str
    status: str
    progress: int
    payload: dict | None
    result: dict | None
    error: str | None
    requested_by: uuid.UUID | None = None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class TaskListParams(BaseModel):
    type: str | None = None
    status: str | None = None


class FetchUniverseRequest(BaseModel):
    exchange: str
    stock_type: str | None = None
    source: str = Field(default="tushare", pattern="^(auto|tushare)$")
    include_details: bool = True


class FetchQuotesRequest(_OptDateRange):
    exchange: str | None = None
    symbols: list[str] | None = None


class FetchDailyBasicRequest(_OptDateRange):
    pass


class FetchFinancialRequest(_OptDateRange):
    exchange: str
    symbol: str


class RunClusteringRequest(BaseModel):
    algorithm: str = "kmeans"
    n_clusters: int = 10
    window_days: int = 60
    asof_date: str | None = None
    name: str | None = None


class FetchIndustryMetricsRequest(BaseModel):
    industry_key: str = "pig"
    source: str | None = Field(default=None, pattern="^(mock|akshare)$")
    months: int = Field(default=37, ge=1, le=120)


class FetchIndustrySecuritiesRequest(BaseModel):
    industry_key: str = "pig"
    backfill_days: int = Field(default=365, ge=1, le=1825)


MarketDataJobType = Literal[
    "global_index_daily",
    "backfill_global_index",
    "sector_moneyflow",
    "board_snapshot_eod",
    "board_snapshot_rewrite",
    "northbound",
    "dragon_tiger",
    "block_trades",
    "market_moneyflow",
    "share_floats",
    "repurchases",
    "announcements",
    "research_reports",
    "price_limits",
    "sentiment_daily",
    "limit_up_stock_facts",
    "concept_members",
    "company_dossier_backfill",
    "company_dossier_incremental",
    "reconcile",
    "market_metrics",
]


class MarketDataFetchRequest(BaseModel):
    type: MarketDataJobType
    params: dict[str, Any] | None = None
