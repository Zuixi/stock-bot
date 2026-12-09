"""Content feed, briefing, context, and quantitative news-board schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ContentStateStatus = Literal["read", "processed", "ignored", "archived"]
ContentStatusFilter = Literal["new", "read", "processed", "ignored", "archived"]
ImpactLevel = Literal["high", "normal"]


class ContentEntityOut(BaseModel):
    entity_type: str
    entity_id: str


class ContentMetricOut(BaseModel):
    metric_key: str
    period: str | None = None
    value: float | None = None
    value_text: str | None = None
    unit: str | None = None
    source_span: dict[str, Any]


class ContentStockQuoteOut(BaseModel):
    symbol: str
    name: str | None = None
    exchange: str | None = None
    industry: str | None = None
    close: float | None = None
    pct_chg: float | None = None
    trade_date: str | None = None


class ContentItemOut(BaseModel):
    id: int
    content_type: str
    source_name: str
    publisher_tier: str
    publisher: str | None = None
    title: str
    published_at: datetime
    ingested_at: datetime
    url: str
    extracted: dict[str, Any] = Field(default_factory=dict)
    review_status: str
    user_state: str | None = None
    user_note: str | None = None
    entities: list[ContentEntityOut] = Field(default_factory=list)
    metrics: list[ContentMetricOut] = Field(default_factory=list)
    effective: bool | None = None
    ineffective_reasons: list[str] = Field(default_factory=list)
    fine_subtype: str = ""
    event_tags: list[str] = Field(default_factory=list)
    impact: ImpactLevel = "normal"
    in_watchlist: bool = False
    stock_quote: ContentStockQuoteOut | None = None
    target_upside_pct: float | None = None
    extraction_meta: dict[str, Any] = Field(default_factory=dict)


class ContentFeedOut(BaseModel):
    items: list[ContentItemOut] = Field(default_factory=list)
    total: int = 0
    limit: int = 30
    offset: int = 0
    has_more: bool = False
    as_of: datetime | None = None


class ContentStateIn(BaseModel):
    status: ContentStateStatus
    note: str | None = Field(default=None, max_length=2000)


class ContentBatchStateIn(BaseModel):
    ids: list[int] = Field(..., min_length=1, max_length=200)
    status: ContentStateStatus


class ContentBatchStateOut(BaseModel):
    updated: int
    status: ContentStateStatus


class SourceFreshnessOut(BaseModel):
    source_name: str
    content_type: str
    item_count: int
    latest_published_at: datetime | None = None
    latest_ingested_at: datetime | None = None
    median_lag_sec: int | None = None


class NavChannelCountOut(BaseModel):
    key: str
    total: int = 0
    unread: int = 0
    today: int = 0


class MarketBoardBadgeOut(BaseModel):
    latest_date: str | None = None
    row_count: int = 0
    watchlist_hits: int = 0


class ContentNavSummaryOut(BaseModel):
    as_of: datetime | None = None
    watchlist_hits: int = 0
    watchlist_unread: int = 0
    processed_count: int = 0
    archived_count: int = 0
    channels: dict[str, NavChannelCountOut] = Field(default_factory=dict)
    sources: list[SourceFreshnessOut] = Field(default_factory=list)
    dragon_tiger: MarketBoardBadgeOut = Field(default_factory=MarketBoardBadgeOut)
    block_trades: MarketBoardBadgeOut = Field(default_factory=MarketBoardBadgeOut)


class BriefKpisOut(BaseModel):
    watchlist_hits: int = 0
    announcement_high_count: int = 0
    effective_report_count: int = 0
    policy_count: int = 0
    flash_count: int = 0
    dragon_tiger_count: int = 0
    block_trade_count: int = 0


class BriefDragonTigerTopOut(BaseModel):
    symbol: str
    name: str | None = None
    trade_date: str
    close: float | None = None
    pct_change: float | None = None
    net_amount: float | None = None
    reason: str
    in_watchlist: bool = False


class BriefBlockTradeTopOut(BaseModel):
    symbol: str
    name: str | None = None
    trade_date: str
    amount: float | None = None
    discount_pct: float | None = None
    deal_count: int = 1
    inst_buyer: bool = False
    in_watchlist: bool = False


class ContentBriefOut(BaseModel):
    as_of: datetime | None = None
    kpis: BriefKpisOut = Field(default_factory=BriefKpisOut)
    watchlist_items: list[ContentItemOut] = Field(default_factory=list)
    announcement_highlights: list[ContentItemOut] = Field(default_factory=list)
    report_highlights: list[ContentItemOut] = Field(default_factory=list)
    policy_highlights: list[ContentItemOut] = Field(default_factory=list)
    dragon_tiger_top: list[BriefDragonTigerTopOut] = Field(default_factory=list)
    block_trade_top: list[BriefBlockTradeTopOut] = Field(default_factory=list)
    sources: list[SourceFreshnessOut] = Field(default_factory=list)


class TimelineEventOut(BaseModel):
    kind: Literal["announcement", "report", "policy", "news", "dragon_tiger", "block_trade"]
    occurred_at: str
    title: str
    tag: str | None = None
    content_id: int | None = None
    url: str | None = None


class PeerReportSummaryOut(BaseModel):
    symbol: str
    window_days: int = 30
    report_count: int = 0
    ratings: dict[str, int] = Field(default_factory=dict)
    avg_target_price: float | None = None
    min_target_price: float | None = None
    max_target_price: float | None = None


class ContentContextOut(BaseModel):
    item: ContentItemOut
    source_spans: list[dict[str, Any]] = Field(default_factory=list)
    stock_snapshot: ContentStockQuoteOut | None = None
    related_timeline: list[TimelineEventOut] = Field(default_factory=list)
    peer_reports: PeerReportSummaryOut | None = None


class NewsDragonTigerRowOut(BaseModel):
    ts_code: str
    symbol: str
    name: str | None = None
    industry: str | None = None
    trade_date: str
    close: float | None = None
    pct_change: float | None = None
    turnover_rate: float | None = None
    amount: float | None = None
    l_buy: float | None = None
    l_sell: float | None = None
    l_amount: float | None = None
    net_amount: float | None = None
    net_rate: float | None = None
    amount_rate: float | None = None
    reason: str
    in_watchlist: bool = False
    related_content_count: int = 0


class NewsDragonTigerSummaryOut(BaseModel):
    total_count: int = 0
    stock_count: int = 0
    net_buy_count: int = 0
    total_net_amount: float = 0.0
    watchlist_hits: int = 0


class NewsDragonTigerBoardOut(BaseModel):
    trade_date: str | None = None
    available_dates: list[str] = Field(default_factory=list)
    summary: NewsDragonTigerSummaryOut = Field(default_factory=NewsDragonTigerSummaryOut)
    items: list[NewsDragonTigerRowOut] = Field(default_factory=list)


class NewsBlockTradeDealOut(BaseModel):
    price: float | None = None
    volume: float | None = None
    amount: float | None = None
    discount_pct: float | None = None
    buyer: str | None = None
    seller: str | None = None
    inst_buyer: bool = False


class NewsBlockTradeRowOut(BaseModel):
    ts_code: str
    symbol: str
    name: str | None = None
    industry: str | None = None
    trade_date: str
    close: float | None = None
    pct_chg: float | None = None
    deal_count: int = 1
    avg_price: float | None = None
    total_volume: float | None = None
    total_amount: float | None = None
    discount_pct: float | None = None
    inst_buyer: bool = False
    signal_tag: str = "折价成交"
    in_watchlist: bool = False
    related_content_count: int = 0
    deals: list[NewsBlockTradeDealOut] = Field(default_factory=list)


class NewsBlockTradeSummaryOut(BaseModel):
    deal_count: int = 0
    stock_count: int = 0
    total_amount: float = 0.0
    avg_discount_pct: float | None = None
    inst_buy_amount: float = 0.0
    high_discount_count: int = 0
    watchlist_hits: int = 0


class NewsBlockTradeBoardOut(BaseModel):
    trade_date: str | None = None
    available_dates: list[str] = Field(default_factory=list)
    summary: NewsBlockTradeSummaryOut = Field(default_factory=NewsBlockTradeSummaryOut)
    items: list[NewsBlockTradeRowOut] = Field(default_factory=list)
