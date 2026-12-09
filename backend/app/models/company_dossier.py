"""Company Phase 2 dossier ORM models (main business, executives, holders, pledge, audit)."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class CompanyDossierSyncState(Base):
    """Per-stock Phase 2 dossier sync watermark & latest goodwill cache."""

    __tablename__ = "company_dossier_sync_state"

    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), primary_key=True
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="ok", nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    goodwill_yi: Mapped[float | None] = mapped_column(Float, nullable=True)
    goodwill_period: Mapped[date | None] = mapped_column(Date, nullable=True)


class CompanyMainBusiness(Base):
    """TuShare fina_mainbz: product (P) & region (D) revenue/profit/cost breakdown."""

    __tablename__ = "company_main_business"
    __table_args__ = (
        UniqueConstraint(
            "stock_id", "end_date", "bz_type", "bz_item", name="uq_company_main_bz_key"
        ),
        Index("ix_company_main_bz_stock_date", "stock_id", "end_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    bz_type: Mapped[str] = mapped_column(String(4), nullable=False)  # P / D
    bz_item: Mapped[str] = mapped_column(String(200), nullable=False)
    bz_sales: Mapped[float | None] = mapped_column(Float, nullable=True)  # 元
    bz_profit: Mapped[float | None] = mapped_column(Float, nullable=True)  # 元
    bz_cost: Mapped[float | None] = mapped_column(Float, nullable=True)  # 元


class CompanyExecutive(Base):
    """TuShare stk_managers + stk_rewards merged executive profile."""

    __tablename__ = "company_executives"
    __table_args__ = (
        UniqueConstraint("stock_id", "name", "title", name="uq_company_exec_stock_name_title"),
        Index("ix_company_exec_stock", "stock_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    lev: Mapped[str | None] = mapped_column(String(40), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(16), nullable=True)
    edu: Mapped[str | None] = mapped_column(String(64), nullable=True)
    birthday: Mapped[str | None] = mapped_column(String(20), nullable=True)
    begin_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reward_wan: Mapped[float | None] = mapped_column(Float, nullable=True)  # 万元
    hold_vol: Mapped[float | None] = mapped_column(Float, nullable=True)  # 股
    reward_period: Mapped[date | None] = mapped_column(Date, nullable=True)


class CompanyDividend(Base):
    """TuShare dividend: historical cash/stock dividend distribution."""

    __tablename__ = "company_dividends"
    __table_args__ = (
        UniqueConstraint(
            "stock_id",
            "end_date",
            "div_proc",
            "ann_date_key",
            name="uq_company_div_stock_period_proc",
        ),
        Index("ix_company_div_stock_date", "stock_id", "end_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    ann_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ann_date_key: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    div_proc: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    cash_div_tax: Mapped[float | None] = mapped_column(Float, nullable=True)  # 元/股（税前）
    cash_div: Mapped[float | None] = mapped_column(Float, nullable=True)  # 元/股（税后）
    stk_div: Mapped[float | None] = mapped_column(Float, nullable=True)  # 每股送转
    record_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ex_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    pay_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class CompanyTopHolder(Base):
    """TuShare top10_holders & top10_floatholders."""

    __tablename__ = "company_top_holders"
    __table_args__ = (
        UniqueConstraint(
            "stock_id",
            "holder_kind",
            "end_date",
            "holder_name",
            name="uq_company_top_holder_key",
        ),
        Index("ix_company_top_holder_stock_kind_date", "stock_id", "holder_kind", "end_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    holder_kind: Mapped[str] = mapped_column(String(16), nullable=False)  # top10 / float10
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    ann_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    holder_name: Mapped[str] = mapped_column(String(240), nullable=False)
    holder_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hold_amount: Mapped[float | None] = mapped_column(Float, nullable=True)  # 股
    hold_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)  # %
    hold_float_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)  # %
    hold_change: Mapped[float | None] = mapped_column(Float, nullable=True)  # 股


class CompanyHolderNumber(Base):
    """TuShare stk_holdernumber: shareholder count time series."""

    __tablename__ = "company_holder_numbers"
    __table_args__ = (
        UniqueConstraint("stock_id", "end_date", name="uq_company_holder_num_stock_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    ann_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    holder_num: Mapped[int] = mapped_column(Integer, nullable=False)


class CompanyHolderTrade(Base):
    """TuShare stk_holdertrade: insider & major shareholder buy/sell disclosures."""

    __tablename__ = "company_holder_trades"
    __table_args__ = (
        UniqueConstraint(
            "stock_id", "ann_date", "holder_name", "in_de", name="uq_company_holder_trade_key"
        ),
        Index("ix_company_holder_trade_stock_date", "stock_id", "ann_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    ann_date: Mapped[date] = mapped_column(Date, nullable=False)
    holder_name: Mapped[str] = mapped_column(String(240), nullable=False)
    holder_type: Mapped[str | None] = mapped_column(String(16), nullable=True)  # G / P / C
    in_de: Mapped[str] = mapped_column(String(8), nullable=False)  # IN / DE
    change_vol: Mapped[float | None] = mapped_column(Float, nullable=True)  # 股
    change_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)  # %
    after_share: Mapped[float | None] = mapped_column(Float, nullable=True)  # 股
    after_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)  # %
    avg_price: Mapped[float | None] = mapped_column(Float, nullable=True)


class CompanyPledgeStat(Base):
    """TuShare pledge_stat: equity pledge ratio & counts."""

    __tablename__ = "company_pledge_stats"
    __table_args__ = (
        UniqueConstraint("stock_id", "end_date", name="uq_company_pledge_stock_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    pledge_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unrest_pledge: Mapped[float | None] = mapped_column(Float, nullable=True)  # 万股
    rest_pledge: Mapped[float | None] = mapped_column(Float, nullable=True)  # 万股
    total_share: Mapped[float | None] = mapped_column(Float, nullable=True)  # 万股
    pledge_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)  # %


class CompanyAuditOpinion(Base):
    """TuShare fina_audit: annual financial audit opinion & accounting firm."""

    __tablename__ = "company_audit_opinions"
    __table_args__ = (UniqueConstraint("stock_id", "end_date", name="uq_company_audit_stock_date"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    ann_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    audit_result: Mapped[str] = mapped_column(String(80), nullable=False)
    audit_fees: Mapped[float | None] = mapped_column(Float, nullable=True)  # 元
    audit_agency: Mapped[str | None] = mapped_column(String(160), nullable=True)
    audit_sign: Mapped[str | None] = mapped_column(String(200), nullable=True)


class CompanyEarningsEvent(Base):
    """TuShare forecast & express: earnings guidance and quick reports."""

    __tablename__ = "company_earnings_events"
    __table_args__ = (
        UniqueConstraint(
            "stock_id",
            "event_kind",
            "end_date",
            "ann_date",
            name="uq_company_earnings_event_key",
        ),
        Index("ix_company_earnings_event_stock_date", "stock_id", "ann_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stock_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    event_kind: Mapped[str] = mapped_column(String(16), nullable=False)  # forecast / express
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    ann_date: Mapped[date] = mapped_column(Date, nullable=False)
    event_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    p_change_min: Mapped[float | None] = mapped_column(Float, nullable=True)  # %
    p_change_max: Mapped[float | None] = mapped_column(Float, nullable=True)  # %
    net_profit_min_yi: Mapped[float | None] = mapped_column(Float, nullable=True)  # 亿元
    net_profit_max_yi: Mapped[float | None] = mapped_column(Float, nullable=True)  # 亿元
    revenue_yi: Mapped[float | None] = mapped_column(Float, nullable=True)  # 亿元
    eps: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
