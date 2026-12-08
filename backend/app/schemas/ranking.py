"""Public market rankings schemas."""

from __future__ import annotations

from typing import Literal

from app.schemas.common import RankingHeaderOut, StockRankBase

RankingType = Literal["gainers", "losers", "amount", "turnover_rate", "volume"]


class RankingItemOut(StockRankBase):
    amount: float | None = None
    volume: float | None = None
    turnover_rate: float | None = None


class RankingResponseOut(RankingHeaderOut):
    type: RankingType
    items: list[RankingItemOut]
