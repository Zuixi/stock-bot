"""Stock and StockHistory ORM models."""

from __future__ import annotations

from datetime import date
from typing import Literal

from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t

ExchangeName = Literal["Shanghai_Stocks", "Shenzen_Stocks", "Beijing_Stocks"]
EXCHANGE_CHECK = t.ck(
    "chk_exchange", "exchange IN ('Shanghai_Stocks', 'Shenzen_Stocks', 'Beijing_Stocks')"
)


class StockUserTag(Base):
    __tablename__ = "stock_user_tags"
    __table_args__ = t.tbl(
        "u:uq_stock_user_tag:user_id,symbol,tag_name "
        "i:idx_user_tag_user_id:user_id i:idx_user_tag_symbol:symbol i:idx_user_tag_name:tag_name"
    )
    id: Mapped[t.IntPK]
    user_id: Mapped[t.UuidCol]
    symbol: Mapped[str] = mapped_column(nullable=False)
    tag_name: Mapped[str] = mapped_column(nullable=False)
    created_at: Mapped[t.CreatedAt]


class _StockCols(Base):
    __abstract__ = True
    id: Mapped[t.IntPK]
    exchange: Mapped[str] = mapped_column(nullable=False)
    symbol: Mapped[str] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(nullable=False)
    area: Mapped[str | None]
    industry: Mapped[str | None]
    full_name: Mapped[t.OptText]
    enname: Mapped[str | None]
    cnspell: Mapped[str | None]
    market: Mapped[str | None]
    curr_type: Mapped[str | None]
    list_status: Mapped[str | None]
    list_date: Mapped[date | None]
    delist_date: Mapped[date | None]
    is_hs: Mapped[str | None]
    act_name: Mapped[str | None]
    act_ent_type: Mapped[str | None]
    category: Mapped[str] = mapped_column(nullable=False)
    csrc_code: Mapped[str | None]
    csrc_desc: Mapped[str | None]
    province: Mapped[str | None]
    status: Mapped[str | None]
    detail: Mapped[t.OptJson]
    asof: Mapped[t.DtTZ]
    created_at: Mapped[t.CreatedAt]


class Stock(_StockCols):
    __tablename__ = "stocks"
    __table_args__ = t.tbl(
        "u:uq_stocks_exchange_symbol:exchange,symbol i:idx_stocks_exchange:exchange "
        "i:idx_stocks_category:exchange,category i:idx_stocks_symbol:symbol i:idx_stocks_asof:asof",
        EXCHANGE_CHECK,
    )
    updated_at: Mapped[t.UpdatedAt]


class StockHistory(_StockCols):
    __tablename__ = "stocks_history"
    __table_args__ = t.tbl(
        "i:idx_stocks_history_key:exchange,symbol,asof i:idx_stocks_history_asof:asof"
    )
    source_url: Mapped[t.OptText]
    raw: Mapped[t.OptJson]
