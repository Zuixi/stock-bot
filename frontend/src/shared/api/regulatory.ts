import { apiGetCamel } from "./client";

export type RegulatoryDirection = "up" | "down";
export type RegulatoryStatus = "triggered" | "near" | "watch";

export interface RegulatoryNextTrigger { price: number; neededPct: number; partialPct: number; limitPct: number; feasible: boolean; }
export interface RegulatoryHistoryItem { symbol: string; name: string; board: string; direction: RegulatoryDirection; dev3Pct: number; }
export interface RegulatoryHistoryDay { tradeDate: string; items: RegulatoryHistoryItem[]; }

export interface RegulatoryItem {
  symbol: string; name: string; board: string; isSt: boolean;
  direction: RegulatoryDirection; status: RegulatoryStatus;
  close: number; dayPct: number | null; thresholdPct: number;
  dev3Pct: number | null; dev10Pct: number | null; dev30Pct: number | null;
  events10d: number; severeFlags: string[];
  streak: number | null; daysSpan: number | null; boardsInWindow: number | null;
  limitUp: boolean; limitDown: boolean;
  benchmarkCode: string; benchmarkName: string;
  nextTrigger: RegulatoryNextTrigger | null;
}

export interface RegulatoryTurnoverOnly {
  symbol: string; name: string; board: string; isSt: boolean; close: number; dayPct: number | null;
  turnover3dPct: number; turnover3dAvgPct: number; turnoverPrev5AvgPct: number; turnoverRatio: number;
}

export interface RegulatorySummary {
  upTriggered: number; upNear: number; downTriggered: number; downNear: number;
  severe: number; limitUp: number; limitDown: number;
}

export interface RegulatoryThreshold {
  board: string; exchange: string; thresholdPct: number; stThresholdPct: number | null;
  priceLimitPct: number; stPriceLimitPct: number | null; benchmarkCode: string; benchmarkName: string;
}

export interface RegulatoryRadar {
  asOf: string | null; asOfQuality: "complete" | "partial" | "fallback" | "requested";
  staleDays: number | null; degradedReason: string | null;
  summary: RegulatorySummary; items: RegulatoryItem[]; history: RegulatoryHistoryDay[];
  turnoverOnly: RegulatoryTurnoverOnly[]; turnoverAvailable: boolean; turnoverAsOf: string | null;
  thresholds: RegulatoryThreshold[]; caveats: string[];
}

export async function fetchRegulatoryRadar(params: { date?: string; historyDays?: number }): Promise<RegulatoryRadar> {
  const d = await apiGetCamel<RegulatoryRadar>("/api/v1/market/regulatory-anomalies", {
    date: params.date, history_days: params.historyDays,
  });
  return {
    ...d,
    staleDays: d.staleDays ?? null,
    turnoverOnly: d.turnoverOnly ?? [],
    turnoverAvailable: d.turnoverAvailable ?? false,
    turnoverAsOf: d.turnoverAsOf ?? null,
  };
}
