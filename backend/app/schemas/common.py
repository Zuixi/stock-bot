"""Shared schema primitives: pagination, window base, ORM base, common mixins."""

from __future__ import annotations

from datetime import date
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")
AsOfQualityType = Literal["complete", "partial", "fallback"]


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PopByName(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class WindowBase(PopByName):
    days: int
    from_: date | None = Field(default=None, alias="from")
    to: date | None = None
    samples: int = 0


class SymbolName(BaseModel):
    symbol: str
    name: str


class ExSym(BaseModel):
    exchange: str
    symbol: str


class ExSymName(ExSym):
    name: str


class TsStockOut(BaseModel):
    ts_code: str
    symbol: str
    name: str | None = None


class OhlcOpt(BaseModel):
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None


class BoardFlowBase(BaseModel):
    board_code: str
    board_name: str | None = None
    pct_change: float | None = None
    main_net_inflow: float | None = None


class AsOfQualityBase(BaseModel):
    as_of: date | None = None
    as_of_quality: AsOfQualityType = "partial"


class StockRankBase(OrmModel):
    symbol: str
    name: str
    exchange: str | None = None
    close: float | None = None
    pct_chg: float | None = None
    total_mv: float | None = None


class RankingHeaderOut(BaseModel):
    as_of: date
    as_of_quality: AsOfQualityType = "complete"
    as_of_reason: str | None = None
    is_latest_trading_day: bool


class PageParams(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


class PagedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int

    @classmethod
    def build(cls, items: list[T], total: int, params: PageParams) -> PagedResponse[T]:
        return cls(items=items, total=total, page=params.page, page_size=params.page_size)
