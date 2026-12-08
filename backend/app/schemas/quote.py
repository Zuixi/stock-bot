"""Quote request/response schemas."""

from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.common import ExSymName, OrmModel


class _OhlcReqClose(OrmModel):
    trade_date: date
    open: float | None
    high: float | None
    low: float | None
    close: float
    amount: float | None


class DailyQuoteOut(_OhlcReqClose):
    volume: int | None
    adj_factor: float | None


class KlineResponse(ExSymName):
    data: list[DailyQuoteOut]
    adjust: str = "raw"
    adjust_available: bool = True


class LatestQuoteOut(ExSymName):
    trade_date: date
    close: float
    volume: int | None
    amount: float | None
    updated_at: datetime | None = None


class BatchQuotesRequest(BaseModel):
    symbols: list[str]
    start: date | None = None
    end: date | None = None


class BatchQuotesResponse(BaseModel):
    task_id: str
    status: str = "pending"


class IndexDailyOut(_OhlcReqClose):
    pre_close: float | None
    volume: float | None


class IndexKlineResponse(BaseModel):
    ts_code: str
    name: str
    data: list[IndexDailyOut]
