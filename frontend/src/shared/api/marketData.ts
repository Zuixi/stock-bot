import { apiGet, apiGetCamel, camelizeKeys } from "./client";
import {
  mapNorthboundList, mapStaleList,
  type BackendNorthboundEnvelope, type BackendSnapshotEnvelope,
  type NorthboundAmountKind, type NorthboundEnvelope, type StaleEnvelope,
} from "./marketEnvelope";

export type SectorDimension = "industry" | "concept" | "region";
export type SectorLuCountSource = "point_in_time_membership" | "unavailable";

export interface GlobalIndexCard {
  tsCode: string; name: string; market: string; region: "asia" | "americas";
  session: string; timezone: string; currency: string;
  price: number | null; change: number | null; pctChange: number | null;
  spark: number[]; updatedAt: string; dataSource: string;
  priceSource: "realtime" | "realtime_sina" | "eod" | "none";
}

interface BoardMetricsBase {
  boardCode: string; boardName: string | null;
  pctChange: number | null; mainNetInflow: number | null;
  upCount: number | null; downCount: number | null;
}

export interface SectorMoneyflowItem extends BoardMetricsBase {
  superLargeNet: number | null; largeNet: number | null; mainNetRatio: number | null;
  leadStockName: string | null; leadStockCode: string | null; leadStockPct: number | null;
}

export interface NorthboundPoint { date: string; amount: number | null; amountKind: NorthboundAmountKind; }

interface MoneyflowLegs {
  mainNet: number | null; superLargeNet: number | null; largeNet: number | null;
  midNet: number | null; smallNet: number | null;
}

export interface MarketMoneyflowDay extends MoneyflowLegs {
  date: string; mainRatio: number | null; close: number | null; pctChange: number | null; amount: number | null;
}

export interface MarketMoneyflowMarket extends MoneyflowLegs {
  code: string | null; name: string | null; mainRatio: number | null;
}

export interface MarketMoneyflow {
  historyAsOf: string | null;
  historyStaleDays: number | null;
  today: { total: (MoneyflowLegs & { amount: number | null }) | null; markets: MarketMoneyflowMarket[] } | null;
  history: MarketMoneyflowDay[];
}

interface StockRef { tsCode: string; symbol: string; name: string | null; }

export interface DragonTigerItem extends StockRef {
  tradeDate: string; close: number | null; pctChange: number | null;
  turnoverRate: number | null; netAmount: number | null; reason: string;
}

export interface BlockTradeItem extends StockRef {
  tradeDate: string; price: number | null; volume: number | null; amount: number | null;
  buyer: string | null; seller: string | null;
}

export interface ShareFloatItem extends StockRef {
  annDate: string | null; floatDate: string; floatShare: number | null; floatRatio: number | null;
  holderName: string | null; shareType: string | null;
}

export interface RepurchaseItem extends StockRef {
  annDate: string; proc: string; endDate: string | null; vol: number | null; amount: number | null;
}

export interface AnnouncementItem {
  announcementId: string; secCode: string; secName: string | null;
  title: string; announceTime: string; category: "report" | "event"; pdfUrl: string | null;
}

export interface SectorTrendPoint {
  tradeDate: string; mainNetInflow: number | null; pctChange: number | null;
  upCount: number | null; downCount: number | null; luCount: number | null;
}

export interface SectorTrendBoard extends BoardMetricsBase {
  streakOnTopN: number; maxStreakOnTopN: number;
  streakInflow: number; maxStreakInflow: number;
  streakOutflow: number; maxStreakOutflow: number;
  series: SectorTrendPoint[];
}

export interface SectorTrendWindow { days: number; observedDays: number; from: string | null; to: string | null; samples: number; }
export interface LeaderChange { tradeDate: string; boardCode: string; boardName: string | null; }

export interface SectorTrends {
  dimension: string; asOf: string | null; availableFrom: string | null;
  attributionNote: string; luCountSource: SectorLuCountSource; topN: number;
  window: SectorTrendWindow; boards: SectorTrendBoard[];
  missingDays: string[]; leaderChangeCount: number; leaderChanges: LeaderChange[];
}

export const fetchMarketMoneyflow = (): Promise<MarketMoneyflow> =>
  apiGetCamel<MarketMoneyflow>("/api/v1/market/market-moneyflow").then((d) => ({
    historyAsOf: d.historyAsOf ?? null,
    historyStaleDays: d.historyStaleDays ?? null,
    today: d.today ? { total: d.today.total, markets: d.today.markets ?? [] } : null,
    history: d.history ?? [],
  }));

export const fetchGlobalIndices = (): Promise<GlobalIndexCard[]> =>
  apiGetCamel<GlobalIndexCard[]>("/api/v1/market/global-indices");

export const fetchSectorMoneyflow = (
  dimension: "industry" | "concept" | "region",
  limit = 15
): Promise<StaleEnvelope<SectorMoneyflowItem>> =>
  apiGet<BackendSnapshotEnvelope<unknown>>("/api/v1/market/sector-moneyflow", { dimension, limit }).then((b) =>
    mapStaleList(b, (r) => camelizeKeys<SectorMoneyflowItem>(r))
  );

export const fetchNorthbound = (days = 30): Promise<NorthboundEnvelope<NorthboundPoint>> =>
  apiGet<BackendNorthboundEnvelope<{ date: string; amount: number | null; amount_kind?: string | null }>>(
    "/api/v1/market/northbound", { days }
  ).then((b) =>
    mapNorthboundList(b, (r) => ({
      date: r.date,
      amount: r.amount,
      amountKind: r.amount_kind === "net_buy" || r.amount_kind === "turnover" ? r.amount_kind : "unknown",
    }))
  );

export const fetchDragonTiger = (limit = 15, symbol?: string): Promise<DragonTigerItem[]> =>
  apiGetCamel<DragonTigerItem[]>("/api/v1/market/dragon-tiger", { limit, symbol });

export const fetchBlockTrades = (symbol?: string, limit = 15): Promise<BlockTradeItem[]> =>
  apiGetCamel<BlockTradeItem[]>("/api/v1/market/block-trades", { symbol, limit });

export const fetchShareFloats = (symbol?: string, limit = 30): Promise<ShareFloatItem[]> =>
  apiGetCamel<ShareFloatItem[]>("/api/v1/market/share-floats", { symbol, limit });

export const fetchRepurchases = (symbol?: string, limit = 30): Promise<RepurchaseItem[]> =>
  apiGetCamel<RepurchaseItem[]>("/api/v1/market/repurchases", { symbol, limit });

export const fetchAnnouncements = (symbol?: string, limit = 30): Promise<AnnouncementItem[]> =>
  apiGetCamel<AnnouncementItem[]>("/api/v1/market/announcements", { symbol, limit });

export const fetchSectorTrends = (dimension: SectorDimension = "industry", days = 60, topN = 20): Promise<SectorTrends> =>
  apiGetCamel<SectorTrends & { attribution?: unknown }>("/api/v1/market/sector-trends", { dimension, days, top_n: topN })
    .then(({ attribution: _omit, ...d }) => ({
      ...d,
      window: { ...d.window, observedDays: d.window.observedDays ?? d.window.samples },
      boards: (d.boards ?? []).map((b) => ({ ...b, series: b.series ?? [] })),
      missingDays: d.missingDays ?? [],
      leaderChangeCount: d.leaderChangeCount ?? 0,
      leaderChanges: d.leaderChanges ?? [],
    }));

// ---- 宏观大宗商品 / 外汇与美债 / 陆股通季度持仓 ----

interface BackendCommodityItem {
  code: string;
  name: string;
  category: string;
  category_label: string;
  venue: string;
  unit: string;
  currency: string;
  scope: "core" | "extended";
  price: number | null;
  change: number | null;
  pct_change: number | null;
  spark: number[];
  trade_date: string | null;
}

interface BackendCommodityBoard {
  as_of: string | null;
  updated_at: string;
  items: BackendCommodityItem[];
}

export interface CommodityItem {
  code: string;
  name: string;
  category: string;
  categoryLabel: string;
  venue: string;
  unit: string;
  currency: string;
  scope: "core" | "extended";
  price: number | null;
  change: number | null;
  pctChange: number | null;
  spark: number[];
  tradeDate: string | null;
}

export interface CommodityBoard {
  asOf: string | null;
  updatedAt: string;
  items: CommodityItem[];
}

export function fetchCommodities(): Promise<CommodityBoard> {
  return apiGet<BackendCommodityBoard>("/api/v1/market/commodities").then((b) => ({
    asOf: b.as_of,
    updatedAt: b.updated_at,
    items: (b.items ?? []).map((i) => ({
      code: i.code,
      name: i.name,
      category: i.category,
      categoryLabel: i.category_label,
      venue: i.venue,
      unit: i.unit,
      currency: i.currency,
      scope: i.scope,
      price: i.price,
      change: i.change,
      pctChange: i.pct_change,
      spark: i.spark ?? [],
      tradeDate: i.trade_date,
    })),
  }));
}

interface BackendFxRateItem {
  code: string;
  name: string;
  kind: "fx" | "index" | "yield";
  unit: string;
  price: number | null;
  change: number | null;
  pct_change: number | null;
  change_unit: "%" | "bp";
  spark: number[];
  trade_date: string | null;
}

interface BackendFxBoard {
  as_of: string | null;
  updated_at: string;
  items: BackendFxRateItem[];
}

export interface FxRateItem {
  code: string;
  name: string;
  kind: "fx" | "index" | "yield";
  unit: string;
  price: number | null;
  change: number | null;
  pctChange: number | null;
  changeUnit: "%" | "bp";
  spark: number[];
  tradeDate: string | null;
}

export interface FxBoard {
  asOf: string | null;
  updatedAt: string;
  items: FxRateItem[];
}

export function fetchFxRates(): Promise<FxBoard> {
  return apiGet<BackendFxBoard>("/api/v1/market/fx-rates").then((b) => ({
    asOf: b.as_of,
    updatedAt: b.updated_at,
    items: (b.items ?? []).map((i) => ({
      code: i.code,
      name: i.name,
      kind: i.kind,
      unit: i.unit,
      price: i.price,
      change: i.change,
      pctChange: i.pct_change,
      changeUnit: i.change_unit,
      spark: i.spark ?? [],
      tradeDate: i.trade_date,
    })),
  }));
}

interface BackendNorthboundHoldingStock {
  symbol: string;
  ts_code: string;
  name: string;
  industry: string;
  shares_wan: number;
  ratio_pct: number | null;
  market_value_yi: number | null;
  qoq_pct: number | null;
}

interface BackendNorthboundHoldingIndustry {
  industry: string;
  stock_count: number;
  market_value_yi: number | null;
}

interface BackendNorthboundHoldings {
  as_of: string | null;
  published_at: string | null;
  caliber_note: string;
  total_stocks: number;
  top_holdings: BackendNorthboundHoldingStock[];
  top_industries: BackendNorthboundHoldingIndustry[];
}

export interface NorthboundHoldingStock {
  symbol: string;
  tsCode: string;
  name: string;
  industry: string;
  sharesWan: number;
  ratioPct: number | null;
  marketValueYi: number | null;
  qoqPct: number | null;
}

export interface NorthboundHoldingIndustry {
  industry: string;
  stockCount: number;
  marketValueYi: number | null;
}

export interface NorthboundHoldings {
  asOf: string | null;
  publishedAt: string | null;
  caliberNote: string;
  totalStocks: number;
  topHoldings: NorthboundHoldingStock[];
  topIndustries: NorthboundHoldingIndustry[];
}

export function fetchNorthboundHoldings(limit = 10): Promise<NorthboundHoldings> {
  return apiGet<BackendNorthboundHoldings>("/api/v1/market/northbound-holdings", { limit }).then((b) => ({
    asOf: b.as_of,
    publishedAt: b.published_at,
    caliberNote: b.caliber_note,
    totalStocks: b.total_stocks ?? 0,
    topHoldings: (b.top_holdings ?? []).map((s) => ({
      symbol: s.symbol,
      tsCode: s.ts_code,
      name: s.name,
      industry: s.industry,
      sharesWan: s.shares_wan,
      ratioPct: s.ratio_pct,
      marketValueYi: s.market_value_yi,
      qoqPct: s.qoq_pct,
    })),
    topIndustries: (b.top_industries ?? []).map((i) => ({
      industry: i.industry,
      stockCount: i.stock_count,
      marketValueYi: i.market_value_yi,
    })),
  }));
}
