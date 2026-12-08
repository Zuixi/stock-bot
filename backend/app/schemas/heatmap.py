"""Market heatmap treemap response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import AsOfQualityBase, PopByName


class HeatmapStockItem(BaseModel):
    symbol: str
    name: str | None = None
    pct_chg: float
    amount: float | None = None
    total_mv: float | None = None
    sw_l1_code: str | None = None
    concept_code: str | None = None


class HeatmapGroup(BaseModel):
    code: str
    name: str
    count: int


class HeatmapTreemapOut(AsOfQualityBase):
    count: int = 0
    amount_unit: Literal["千元"] = "千元"
    mv_unit: Literal["万元"] = "万元"
    items: list[HeatmapStockItem] = Field(default_factory=list)


class ConceptBoardRef(PopByName):
    board_code: str = Field(serialization_alias="boardCode", validation_alias="boardCode")
    name: str
