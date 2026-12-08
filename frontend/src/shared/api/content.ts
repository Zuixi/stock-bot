import { apiGet, apiPatch, apiPost } from "./client";

export interface ContentEntity {
  entity_type: string;
  entity_id: string;
}

export interface ContentMetric {
  metric_key: string;
  period: string | null;
  value: number | null;
  value_text: string | null;
  unit: string | null;
  source_span: Record<string, unknown>;
}

export interface ContentStockQuote {
  symbol: string;
  name: string | null;
  exchange: string | null;
  industry: string | null;
  close: number | null;
  pct_chg: number | null;
  trade_date: string | null;
}

export interface ContentItem {
  id: number;
  content_type: string;
  source_name: string;
  publisher_tier: string;
  publisher: string | null;
  title: string;
  published_at: string;
  ingested_at: string;
  url: string;
  extracted: Record<string, unknown>;
  review_status: string;
  user_state: string | null;
  user_note?: string | null;
  entities: ContentEntity[];
  metrics: ContentMetric[];
  effective: boolean | null;
  ineffective_reasons: string[];
  fine_subtype?: string;
  event_tags?: string[];
  impact?: "high" | "normal";
  in_watchlist?: boolean;
  stock_quote?: ContentStockQuote | null;
  target_upside_pct?: number | null;
  extraction_meta?: {
    mode?: string;
    ai_enabled?: boolean;
    slots?: Record<string, string>;
  };
}

export interface ContentFeedResponse {
  items: ContentItem[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  as_of: string | null;
}

export interface ContentFilters {
  content_type?: string;
  content_types?: string;
  subtype?: string;
  entity_type?: string;
  entity_id?: string;
  symbol?: string;
  status?: string;
  watchlist_only?: boolean;
  impact?: "high" | "normal";
  window?: "1d" | "3d" | "7d" | "30d" | "all";
  q?: string;
  sort?: "published_at" | "priority";
  include_ineffective?: boolean;
  limit?: number;
  offset?: number;
}

export type ContentStateStatus = "read" | "processed" | "ignored" | "archived";

export interface SourceFreshness {
  source_name: string;
  content_type: string;
  item_count: number;
  latest_published_at: string | null;
  latest_ingested_at: string | null;
  median_lag_sec: number | null;
}

export interface NavChannelCount {
  key: string;
  total: number;
  unread: number;
  today: number;
}

export interface MarketBoardBadge {
  latest_date: string | null;
  row_count: number;
  watchlist_hits: number;
}

export interface ContentNavSummary {
  as_of: string | null;
  watchlist_hits: number;
  watchlist_unread: number;
  processed_count: number;
  archived_count: number;
  channels: Record<string, NavChannelCount>;
  sources: SourceFreshness[];
  dragon_tiger: MarketBoardBadge;
  block_trades: MarketBoardBadge;
}

export interface BriefKpis {
  watchlist_hits: number;
  announcement_high_count: number;
  effective_report_count: number;
  policy_count: number;
  flash_count: number;
  dragon_tiger_count: number;
  block_trade_count: number;
}

export interface BriefDragonTigerTop {
  symbol: string;
  name: string | null;
  trade_date: string;
  close: number | null;
  pct_change: number | null;
  net_amount: number | null;
  reason: string;
  in_watchlist: boolean;
}

export interface BriefBlockTradeTop {
  symbol: string;
  name: string | null;
  trade_date: string;
  amount: number | null;
  discount_pct: number | null;
  deal_count: number;
  inst_buyer: boolean;
  in_watchlist: boolean;
}

export interface ContentBrief {
  as_of: string | null;
  kpis: BriefKpis;
  watchlist_items: ContentItem[];
  announcement_highlights: ContentItem[];
  report_highlights: ContentItem[];
  policy_highlights: ContentItem[];
  dragon_tiger_top: BriefDragonTigerTop[];
  block_trade_top: BriefBlockTradeTop[];
  sources: SourceFreshness[];
}

export interface TimelineEvent {
  kind: "announcement" | "report" | "policy" | "news" | "dragon_tiger" | "block_trade";
  occurred_at: string;
  title: string;
  tag: string | null;
  content_id: number | null;
  url: string | null;
}

export interface PeerReportSummary {
  symbol: string;
  window_days: number;
  report_count: number;
  ratings: Record<string, number>;
  avg_target_price: number | null;
  min_target_price: number | null;
  max_target_price: number | null;
}

export interface ContentContext {
  item: ContentItem;
  source_spans: Array<Record<string, unknown>>;
  stock_snapshot: ContentStockQuote | null;
  related_timeline: TimelineEvent[];
  peer_reports: PeerReportSummary | null;
}

export interface NewsDragonTigerRow {
  ts_code: string;
  symbol: string;
  name: string | null;
  industry: string | null;
  trade_date: string;
  close: number | null;
  pct_change: number | null;
  turnover_rate: number | null;
  amount: number | null;
  l_buy: number | null;
  l_sell: number | null;
  l_amount: number | null;
  net_amount: number | null;
  net_rate: number | null;
  amount_rate: number | null;
  reason: string;
  in_watchlist: boolean;
  related_content_count: number;
}

export interface NewsDragonTigerBoard {
  trade_date: string | null;
  available_dates: string[];
  summary: {
    total_count: number;
    stock_count: number;
    net_buy_count: number;
    total_net_amount: number;
    watchlist_hits: number;
  };
  items: NewsDragonTigerRow[];
}

export interface NewsBlockTradeDeal {
  price: number | null;
  volume: number | null;
  amount: number | null;
  discount_pct: number | null;
  buyer: string | null;
  seller: string | null;
  inst_buyer: boolean;
}

export interface NewsBlockTradeRow {
  ts_code: string;
  symbol: string;
  name: string | null;
  industry: string | null;
  trade_date: string;
  close: number | null;
  pct_chg: number | null;
  deal_count: number;
  avg_price: number | null;
  total_volume: number | null;
  total_amount: number | null;
  discount_pct: number | null;
  inst_buyer: boolean;
  signal_tag: string;
  in_watchlist: boolean;
  related_content_count: number;
  deals: NewsBlockTradeDeal[];
}

export interface NewsBlockTradeBoard {
  trade_date: string | null;
  available_dates: string[];
  summary: {
    deal_count: number;
    stock_count: number;
    total_amount: number;
    avg_discount_pct: number | null;
    inst_buy_amount: number;
    high_discount_count: number;
    watchlist_hits: number;
  };
  items: NewsBlockTradeRow[];
}

export function fetchContent(filters: ContentFilters = {}): Promise<ContentItem[]> {
  return apiGet<ContentItem[]>("/api/v1/content", { ...filters });
}

export function fetchContentFeed(filters: ContentFilters = {}): Promise<ContentFeedResponse> {
  return apiGet<ContentFeedResponse>("/api/v1/content/feed", { ...filters });
}

export function fetchContentNavSummary(): Promise<ContentNavSummary> {
  return apiGet<ContentNavSummary>("/api/v1/content/nav-summary");
}

export function fetchContentBrief(): Promise<ContentBrief> {
  return apiGet<ContentBrief>("/api/v1/content/brief");
}

export function fetchContentContext(contentId: number): Promise<ContentContext> {
  return apiGet<ContentContext>(`/api/v1/content/${contentId}/context`);
}

export async function updateContentState(
  id: number,
  status: ContentStateStatus,
  note?: string | null
): Promise<void> {
  await apiPatch<unknown>(`/api/v1/content/${id}/state`, { status, note });
}

export function batchUpdateContentState(
  ids: number[],
  status: ContentStateStatus
): Promise<{ updated: number; status: ContentStateStatus }> {
  return apiPost<{ updated: number; status: ContentStateStatus }>("/api/v1/content/batch-state", {
    ids,
    status,
  });
}

export function fetchNewsDragonTiger(params: {
  date?: string;
  watchlist_only?: boolean;
  direction?: "all" | "net_buy" | "net_sell";
  q?: string;
  limit?: number;
} = {}): Promise<NewsDragonTigerBoard> {
  return apiGet<NewsDragonTigerBoard>("/api/v1/content/market/dragon-tiger", params);
}

export function fetchNewsBlockTrades(params: {
  date?: string;
  watchlist_only?: boolean;
  signal?: "all" | "high_discount" | "premium" | "inst_buyer";
  q?: string;
  limit?: number;
} = {}): Promise<NewsBlockTradeBoard> {
  return apiGet<NewsBlockTradeBoard>("/api/v1/content/market/block-trades", params);
}
