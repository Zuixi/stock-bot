"""Concept board and new-stocks response schemas."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import ExSymName, SymbolName
from app.schemas.limit_up import EchelonOut


class _ConceptAsOf(BaseModel):
    as_of: date | None
    membership_as_of: date | None


class _BoardCounts(BaseModel):
    up_count: int
    flat_count: int
    down_count: int
    avg_pct: float | None = None


class BoardLeaderOut(SymbolName):
    change_percent: float | None = None


class BoardItemOut(_BoardCounts):
    board_code: str
    board_name: str
    member_count: int
    unresolved_count: int
    priced_count: int
    main_net_inflow: float | None = None
    main_net_ratio: float | None = None
    lead_stock_name: str | None = None
    lead_stock_code: str | None = None
    lead_stock_pct: float | None = None
    leaders: list[BoardLeaderOut] = Field(default_factory=list)


class ConceptListOut(_ConceptAsOf):
    price_source: Literal["local_agg"]
    flow_source: Literal["em_clist"] | None
    total: int
    degraded_reason: str | None = None
    items: list[BoardItemOut] = Field(default_factory=list)


class ConceptKpisOut(BaseModel):
    zt_count: int
    max_streak: int
    leader_symbol: str | None = None
    leader_name: str | None = None


class ConceptDetailOut(_ConceptAsOf):
    source: Literal["em_clist"]
    degraded_reason: str | None = None
    board: BoardItemOut
    kpis: ConceptKpisOut
    echelons: list[EchelonOut] = Field(default_factory=list)
    unresolved_count: int
    stock_count: int


class ConceptBySymbolItemOut(BaseModel):
    board_code: str
    board_name: str
    pct_change: float | None = None


class ConceptBySymbolOut(_ConceptAsOf):
    items: list[ConceptBySymbolItemOut] = Field(default_factory=list)


class NewStockKpisOut(_BoardCounts):
    unpriced_count: int
    limit_up_count: int
    unbroken_count: int
    above_first_open_count: int


class NewStockItemOut(ExSymName):
    list_date: date | None = None
    listed_trade_days: int
    pct_chg: float | None = None
    close: float | None = None
    turnover_rate: float | None = None
    circ_mv: float | None = None
    amount: float | None = None
    streak: int | None = None
    is_lu: bool
    never_broken: bool | None = None
    first_open: float | None = None
    above_first_open: bool | None = None


class NewStocksOut(_ConceptAsOf):
    board_code: str
    board_name: str
    source: Literal["em_clist"]
    degraded_reason: str | None = None
    unresolved_count: int
    kpis: NewStockKpisOut
    items: list[NewStockItemOut] = Field(default_factory=list)
