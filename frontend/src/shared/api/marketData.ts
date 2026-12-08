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
