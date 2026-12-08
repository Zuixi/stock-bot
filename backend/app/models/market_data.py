"""Market-data face models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t


class _TdBase(Base):
    __abstract__ = True
    id: Mapped[t.BigIntPK]
    trade_date: Mapped[t.DateCol]


class _SentCounts(_TdBase):
    __abstract__ = True
    zt_count: Mapped[t.Int0]
    dt_count: Mapped[t.Int0]
    zb_count: Mapped[t.Int0]
    max_streak: Mapped[t.Int0]


class _BreadthCols(_TdBase):
    __abstract__ = True
    up_count: Mapped[t.Int0]
    down_count: Mapped[t.Int0]
    flat_count: Mapped[t.Int0]
    limit_up_count: Mapped[t.OptInt]
    amount: Mapped[t.Dec20_4]
    source: Mapped[str] = t.src("local_calc", 16)
    observed_at: Mapped[t.CreatedAt]


class SectorMoneyflowSnapshot(_TdBase):
    __tablename__ = "sector_moneyflow_snapshots"
    __table_args__ = t.tbl(
        "u:uq_sector_moneyflow_dim_code_date:trade_date,dimension,board_code "
        "i:ix_sector_moneyflow_dim_date:dimension,trade_date"
    )
    dimension: Mapped[t.Str16]
    board_code: Mapped[t.Str16]
    board_name: Mapped[t.OptStr32]
    pct_change: Mapped[t.OptFloat]
    main_net_inflow: Mapped[t.OptFloat]
    super_large_net: Mapped[t.OptFloat]
    large_net: Mapped[t.OptFloat]
    main_net_ratio: Mapped[t.OptFloat]
    up_count: Mapped[t.OptInt]
    down_count: Mapped[t.OptInt]
    lead_stock_name: Mapped[t.OptStr32]
    lead_stock_code: Mapped[t.OptStr12]
    lead_stock_pct: Mapped[t.OptFloat]
    amount: Mapped[t.Dec20_4]
    flat_count: Mapped[t.OptInt]
    capture_kind: Mapped[str] = t.src("poll", 16, sdef=True)
    updated_at: Mapped[t.UpdatedAt]


class MarketMoneyflowDaily(_TdBase):
    __tablename__ = "market_moneyflow_daily"
    __table_args__ = t.tbl("u:uq_market_moneyflow_date:trade_date")
    main_net: Mapped[t.OptFloat]
    super_large_net: Mapped[t.OptFloat]
    large_net: Mapped[t.OptFloat]
    mid_net: Mapped[t.OptFloat]
    small_net: Mapped[t.OptFloat]
    main_ratio: Mapped[t.OptFloat]
    close: Mapped[t.OptFloat]
    pct_change: Mapped[t.OptFloat]
    amount: Mapped[t.OptFloat]
    source: Mapped[str] = t.src("em:fflow_daykline")


class DragonTigerEntry(_TdBase):
    __tablename__ = "dragon_tiger_entries"
    __table_args__ = t.tbl("u:uq_dragon_tiger_date_code_reason:trade_date,ts_code,reason")
    ts_code: Mapped[t.Str16]
    name: Mapped[t.OptStr32]
    close: Mapped[t.OptFloat]
    pct_change: Mapped[t.OptFloat]
    turnover_rate: Mapped[t.OptFloat]
    amount: Mapped[t.OptFloat]
    l_buy: Mapped[t.OptFloat]
    l_sell: Mapped[t.OptFloat]
    l_amount: Mapped[t.OptFloat]
    net_amount: Mapped[t.OptFloat]
    net_rate: Mapped[t.OptFloat]
    amount_rate: Mapped[t.OptFloat]
    float_values: Mapped[t.OptFloat]
    reason: Mapped[str] = mapped_column(String(160), nullable=False)
    source: Mapped[str] = t.src("tushare:top_list")


class NorthboundDaily(_TdBase):
    __tablename__ = "northbound_daily"
    __table_args__ = t.tbl(
        "u:uq_northbound_date:trade_date",
        t.ck("ck_northbound_amount_kind", "amount_kind IN ('net_buy', 'turnover')"),
    )
    amount: Mapped[t.OptFloat]
    amount_kind: Mapped[t.Str16]
    source: Mapped[str] = t.src("tushare:moneyflow_hsgt")


class BlockTrade(_TdBase):
    __tablename__ = "block_trades"
    __table_args__ = t.tbl("u:uq_block_trades_dedupe:trade_date,ts_code,buyer,seller,price,volume")
    ts_code: Mapped[t.Str16]
    price: Mapped[t.OptFloat]
    volume: Mapped[t.OptFloat]
    amount: Mapped[t.OptFloat]
    buyer: Mapped[t.OptText]
    seller: Mapped[t.OptText]
    source: Mapped[str] = t.src("tushare:block_trade")


class ShareFloat(Base):
    __tablename__ = "share_floats"
    __table_args__ = t.tbl("u:uq_share_floats_dedupe:ann_date,ts_code,holder_name,share_type")
    id: Mapped[t.BigIntPK]
    ann_date: Mapped[t.OptDate]
    float_date: Mapped[t.DateCol]
    ts_code: Mapped[t.Str16]
    float_share: Mapped[t.OptFloat]
    float_ratio: Mapped[t.OptFloat]
    holder_name: Mapped[t.OptText]
    share_type: Mapped[t.OptStr64]
    source: Mapped[str] = t.src("tushare:share_float")


class StockRepurchase(Base):
    __tablename__ = "stock_repurchases"
    __table_args__ = t.tbl("u:uq_stock_repurchases_dedupe:ann_date,ts_code,proc")
    id: Mapped[t.BigIntPK]
    ann_date: Mapped[t.DateCol]
    ts_code: Mapped[t.Str16]
    end_date: Mapped[t.OptDate]
    proc: Mapped[t.Str16]
    exp_date: Mapped[t.OptDate]
    vol: Mapped[t.OptFloat]
    amount: Mapped[t.OptFloat]
    high_limit: Mapped[t.OptFloat]
    low_limit: Mapped[t.OptFloat]
    source: Mapped[str] = t.src("tushare:repurchase")


class Announcement(Base):
    __tablename__ = "announcements"
    __table_args__ = t.tbl("u:uq_announcements_cninfo_id:announcement_id")
    id: Mapped[t.BigIntPK]
    announcement_id: Mapped[t.Str32]
    sec_code: Mapped[t.Str12]
    sec_name: Mapped[t.OptStr64]
    title: Mapped[t.ReqText]
    announce_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    category: Mapped[t.Str16]
    pdf_url: Mapped[t.OptText]
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class StockPriceLimit(_TdBase):
    __tablename__ = "stock_price_limits"
    __table_args__ = t.tbl("u:uq_price_limit_date_stock:trade_date,stock_id")
    stock_id: Mapped[t.ReqInt]
    ts_code: Mapped[t.Str16]
    pre_close: Mapped[t.Num12_4]
    up_limit: Mapped[t.Num12_4]
    down_limit: Mapped[t.Num12_4]
    created_at: Mapped[t.CreatedAt]


class MarketSentimentDaily(_SentCounts):
    __tablename__ = "market_sentiment_daily"
    __table_args__ = t.tbl("u:uq_sentiment_daily_date:trade_date")
    broken_rate: Mapped[t.OptFloat]
    yzt_avg_pct: Mapped[t.OptFloat]
    yzt_avg_open_premium: Mapped[t.OptFloat]
    yzt_n: Mapped[t.Int0]
    promo_1to2: Mapped[t.OptFloat]
    promo_1to2_n: Mapped[t.Int0]
    promo_2to3: Mapped[t.OptFloat]
    promo_2to3_n: Mapped[t.Int0]
    max_streak_symbol: Mapped[t.OptStr10]
    source: Mapped[str] = t.src("local_calc", 16)


class MarketLimitUpStockDaily(_TdBase):
    __tablename__ = "market_limit_up_stock_daily"
    __table_args__ = t.tbl("u:uq_limit_up_stock_daily_date_stock:trade_date,stock_id")
    stock_id: Mapped[t.ReqInt]
    symbol: Mapped[t.Str16]
    is_lu: Mapped[t.ReqBool]
    touched: Mapped[t.ReqBool]
    is_zb: Mapped[t.ReqBool]
    prev_is_lu: Mapped[t.ReqBool]
    streak: Mapped[t.Int0]
    days_span: Mapped[t.OptInt]
    boards_in_window: Mapped[t.OptInt]
    missing_days: Mapped[t.OptInt]
    seal_time: Mapped[t.OptStr8]
    seal_fund: Mapped[t.Dec20_4]
    break_count: Mapped[t.OptInt]
    fact_source: Mapped[str] = t.src("local_calc", 16)
    enrich_source: Mapped[t.OptStr16]
    observed_at: Mapped[t.CreatedAt]


class MarketSentimentIntraday(_SentCounts):
    __tablename__ = "market_sentiment_intraday"
    __table_args__ = t.tbl("u:uq_market_sentiment_intraday_date_captured:trade_date,captured_at")
    captured_at: Mapped[t.DtTZ]


class MarketBreadthDaily(_BreadthCols):
    __tablename__ = "market_breadth_daily"
    __table_args__ = t.tbl("u:uq_market_breadth_daily_date:trade_date")
    limit_down_count: Mapped[t.OptInt]
    median_pct: Mapped[t.OptFloat]
    mean_pct: Mapped[t.OptFloat]


class MarketBreadthBucketDaily(_TdBase):
    __tablename__ = "market_breadth_bucket_daily"
    __table_args__ = t.tbl("u:uq_market_breadth_bucket_daily_date_bucket:trade_date,bucket")
    bucket: Mapped[t.Str16]
    count: Mapped[t.Int0]


class MarketIndustryDaily(_BreadthCols):
    __tablename__ = "market_industry_daily"
    __table_args__ = t.tbl("u:uq_market_industry_daily_date_code:trade_date,industry_code")
    industry_code: Mapped[t.Str16]
    industry_name: Mapped[t.Str32]
    pct_chg: Mapped[t.OptFloat]
    breadth: Mapped[t.OptFloat]
    attribution: Mapped[str] = t.src("current_sw_snapshot")
