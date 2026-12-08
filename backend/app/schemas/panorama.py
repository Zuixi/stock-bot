"""A-share market panorama response schemas."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.common import AsOfQualityBase, BoardFlowBase, WindowBase

StructureState = Literal["broad_rally", "structured", "broad_decline", "concentration"]
StructureTone = Literal["hot", "neutral", "cold", "extreme"]


class PanoramaWindowOut(WindowBase):
    pass


class _BreadthCore(BaseModel):
    up_count: int
    down_count: int
    flat_count: int
    limit_up_count: int | None = None
    amount: float | None = None


class PanoramaBreadthPointOut(_BreadthCore):
    trade_date: date
    limit_down_count: int | None = None
    median_pct: float | None = None
    mean_pct: float | None = None
    up_ratio: float | None = None


class PanoramaBreadthOut(BaseModel):
    latest: PanoramaBreadthPointOut | None = None
    previous: PanoramaBreadthPointOut | None = None
    series: list[PanoramaBreadthPointOut] = []


class PanoramaBucketOut(BaseModel):
    bucket: str
    count: int


class PanoramaIndustryOut(_BreadthCore):
    industry_code: str
    industry_name: str
    pct_chg: float | None = None
    breadth: float | None = None
    rank: int
    rank_delta: int | None = None
    attribution: str = "current_sw_snapshot"


class PanoramaStructurePointOut(BaseModel):
    trade_date: date
    up_ratio: float | None = None
    top3_share: float | None = None
    hhi: float | None = None
    dispersion: float | None = None
    state: StructureState
    label: str
    tone: StructureTone


class PanoramaStructureOut(BaseModel):
    current: PanoramaStructurePointOut | None = None
    series: list[PanoramaStructurePointOut] = []


class PanoramaFlowItemOut(BoardFlowBase):
    net_ratio: float | None = None


class PanoramaFlowsOut(BaseModel):
    as_of: date
    available_from: date | None = None
    top_in: list[PanoramaFlowItemOut] = []
    top_out: list[PanoramaFlowItemOut] = []


class PanoramaFreshnessOut(BaseModel):
    breadth_as_of: date | None = None
    industry_as_of: date | None = None
    flow_as_of: date | None = None
    flow_available_from: date | None = None


class MarketPanoramaOut(AsOfQualityBase):
    expected_as_of: date | None = None
    stale: bool | None = None
    lag_days: int | None = None
    window: PanoramaWindowOut
    breadth: PanoramaBreadthOut
    buckets: list[PanoramaBucketOut] = []
    industries: list[PanoramaIndustryOut] = []
    structure: PanoramaStructureOut
    flows: PanoramaFlowsOut | None = None
    freshness: PanoramaFreshnessOut
