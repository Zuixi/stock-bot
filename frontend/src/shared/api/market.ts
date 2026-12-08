import { apiGet, apiGetCamel } from "./client";
import {
  mapBoardStocks, mapHotBoards, mapMarketList,
  type AsOfQuality, type BackendBoardStockOut, type BackendHotBoardsOut, type BackendMarketListOut,
  type BoardStockRow, type HotBoardsEnvelope, type MarketListEnvelope,
} from "./marketEnvelope";
import type { KLinePoint, KlineResult, MarketIndex, SectorSummary, SseIntradayResponse } from "@/shared/types";

export interface DistributionItem { range: string; count: number; }
export interface CapitalFlowItem { name: string; inflow: number; outflow: number; }
export interface HotBoardLeader {
  symbol: string;
  name: string;
  changePercent: number;
}

export interface HotBoardItem {
  id: string;
  name: string;
  code: string;
  changePercent: number;
  upCount: number;
  flatCount: number;
  downCount: number;
  leaders: HotBoardLeader[];
  mainNetInflow?: number | null;
  mainNetRatio?: number | null;
  amount?: number | null;
}

export type HotBoardCategory = "industry" | "concept" | "region";
export type { BoardStockRow };
export type RankingType = "gainers" | "losers" | "amount" | "turnover_rate" | "volume";

export interface RankingItem {
  symbol: string; name: string; exchange?: string | null; close?: number | null;
  pct_chg?: number | null; amount?: number | null; volume?: number | null;
  turnover_rate?: number | null; total_mv?: number | null;
}

export interface RankingResponse {
  asOf: string; asOfQuality: AsOfQuality; asOfReason: string | null;
  isLatestTradingDay: boolean; type: RankingType; items: RankingItem[];
}

export interface SwPerformanceItem {
  code: string; name: string; member_count: number; avg_pct_chg: number;
  total_amount: number | null; up_count: number; down_count: number;
}

export const fetchRankings = (type: RankingType, limit = 10): Promise<RankingResponse> =>
  apiGetCamel<RankingResponse>(`/api/v1/market/rankings?type=${type}&limit=${limit}`, undefined, {
    camelize: { skipKeys: new Set(["items"]) },
  }).then((d) => ({ ...d, asOfQuality: d.asOfQuality ?? "partial", asOfReason: d.asOfReason ?? null }));

export const fetchMarketIndices = (): Promise<MarketIndex[]> => apiGet<MarketIndex[]>("/api/v1/market/indices");
export const fetchDistribution = (): Promise<MarketListEnvelope<DistributionItem>> =>
  apiGet<BackendMarketListOut<DistributionItem>>("/api/v1/market/distribution").then(mapMarketList);
export const fetchSectors = (date?: string): Promise<MarketListEnvelope<SectorSummary>> =>
  apiGet<BackendMarketListOut<SectorSummary>>("/api/v1/market/sectors", date ? { date } : undefined).then(mapMarketList);
export const fetchSwPerformance = (): Promise<MarketListEnvelope<SwPerformanceItem>> =>
  apiGet<BackendMarketListOut<SwPerformanceItem>>("/api/v1/market/sw-industry/performance?limit=31").then(mapMarketList);
export const fetchCapitalFlow = (): Promise<MarketListEnvelope<CapitalFlowItem>> =>
  apiGet<BackendMarketListOut<CapitalFlowItem>>("/api/v1/market/capital-flow").then(mapMarketList);
export const fetchHotBoards = (category: HotBoardCategory): Promise<HotBoardsEnvelope<HotBoardItem>> =>
  apiGet<BackendHotBoardsOut<HotBoardItem>>("/api/v1/market/hot-boards", { category }).then(mapHotBoards);
export const fetchBoardStocks = (boardCode: string, limit = 50): Promise<BoardStockRow[]> =>
  apiGet<BackendBoardStockOut[]>(`/api/v1/market/boards/${boardCode}/stocks`, { limit }).then(mapBoardStocks);
export const fetchSseIntraday = (code: string, date?: string): Promise<SseIntradayResponse> =>
  apiGet<SseIntradayResponse>(`/api/v1/market/sse-snapshots/${code}/intraday`, date ? { date } : undefined);

export async function fetchIndexKline(tsCode: string, days: number): Promise<KlineResult> {
  const end = new Date(), start = new Date();
  start.setDate(end.getDate() - days);
  const resp = await apiGet<{
    data: { trade_date: string; open: number | null; high: number | null; low: number | null; close: number; volume: number | null; amount?: number | null }[];
  }>(`/api/v1/market/indices/${tsCode}/kline`, { start: start.toISOString().slice(0, 10), end: end.toISOString().slice(0, 10) });
  const points: KLinePoint[] = resp.data.map((item) => {
    const open = item.open ?? item.close;
    return {
      date: item.trade_date, open, close: item.close,
      high: item.high ?? Math.max(open, item.close),
      low: item.low ?? Math.min(open, item.close),
      volume: item.volume ?? 0, amount: item.amount ?? undefined,
    };
  });
  return { points, adjustAvailable: true };
}
