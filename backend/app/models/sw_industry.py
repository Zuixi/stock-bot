"""Shenwan (申万) industry classification ORM models."""

from __future__ import annotations

from sqlalchemy import Boolean, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class SwIndustryClass(Base):
    __tablename__ = "sw_industry_classes"
    __table_args__ = t.tbl(
        "u:uq_sw_class_code:industry_code i:idx_sw_class_level:level "
        "i:idx_sw_class_parent:parent_code"
    )
    id: Mapped[t.IntPK]
    industry_code: Mapped[t.Str10]
    level: Mapped[t.ReqInt]
    industry_name: Mapped[t.Str64]
    parent_code: Mapped[t.OptStr10]
    updated_at: Mapped[t.UpdatedAt]


class _SwMemberBase(Base):
    __abstract__ = True
    id: Mapped[t.IntPK]
    industry_code: Mapped[t.Str10]
    stock_code: Mapped[t.Str16]
    symbol: Mapped[t.Str10]
    stock_name: Mapped[t.OptStr64]
    updated_at: Mapped[t.UpdatedAt]


class SwIndustryMember(_SwMemberBase):
    __tablename__ = "sw_industry_members"
    __table_args__ = t.tbl(
        "u:uq_sw_member_code_stock:industry_code,stock_code "
        "i:idx_sw_member_industry:industry_code i:idx_sw_member_symbol:symbol"
    )


_SW_PERIOD_UQ = Index(
    "uq_sw_member_period_code_stock_from_to",
    "industry_code",
    "stock_code",
    "effective_from",
    text("COALESCE(effective_to, DATE '9999-12-31')"),
    unique=True,
)


class SwIndustryMemberPeriod(_SwMemberBase):
    __tablename__ = "sw_industry_member_periods"
    __table_args__ = t.tbl(
        "i:idx_sw_member_period_industry_from:industry_code,effective_from "
        "i:idx_sw_member_period_symbol_from:symbol,effective_from "
        "i:idx_sw_member_period_open:industry_code,effective_to",
        _SW_PERIOD_UQ,
    )
    effective_from: Mapped[t.DateCol]
    effective_to: Mapped[t.OptDate]
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = t.src("tushare:index_member", 32, sdef=True)


class SwMemberIngestRun(Base):
    __tablename__ = "sw_member_ingest_runs"
    __table_args__ = t.tbl("i:idx_sw_member_ingest_started:started_at")
    id: Mapped[t.IntPK]
    started_at: Mapped[t.CreatedAt]
    as_of: Mapped[t.OptDate]
    index_codes: Mapped[t.Int0S]
    rows_upserted: Mapped[t.Int0S]
    rows_inserted: Mapped[t.Int0S]
    rows_updated: Mapped[t.Int0S]
    fully_ingested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    zero_row_indices: Mapped[t.Int0S]
    status: Mapped[str] = t.src("ok", 16, sdef=True)
    detail: Mapped[str | None] = mapped_column(String(512))


class StockCustomSwTag(Base):
    __tablename__ = "stock_custom_sw_tags"
    __table_args__ = t.tbl(
        "u:uq_custom_sw_tag:symbol,industry_code "
        "i:idx_custom_sw_tag_symbol:symbol i:idx_custom_sw_tag_code:industry_code"
    )
    id: Mapped[t.IntPK]
    symbol: Mapped[t.Str10]
    industry_code: Mapped[t.Str10]
    created_at: Mapped[t.CreatedAt]


class SwL1SentimentDaily(Base):
    """Pre-aggregated daily SW L1 sector sentiment facts (~31 rows per trading day)."""

    __tablename__ = "sw_l1_sentiment_daily"
    __table_args__ = t.tbl(
        "u:uq_sw_l1_sentiment_date_code:trade_date,l1_code "
        "i:idx_sw_l1_sentiment_code_date:l1_code,trade_date"
    )
    id: Mapped[t.IntPK]
    trade_date: Mapped[t.DateCol]
    l1_code: Mapped[t.Str10]
    l1_name: Mapped[t.Str64]
    member_count: Mapped[t.Int0S]
    total_amount: Mapped[t.Num20_2]
    amount_share_pct: Mapped[t.Num12_4]
    advance_ratio: Mapped[t.Num8_4]
    above_ma20_ratio: Mapped[t.Num8_4]
    avg_turnover_rate: Mapped[t.Num12_4]
    pct_chg_avg: Mapped[t.Num8_4]
    pe_ttm_median: Mapped[t.Num12_4]
    updated_at: Mapped[t.UpdatedAt]
