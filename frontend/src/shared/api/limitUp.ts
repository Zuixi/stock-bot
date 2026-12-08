import { apiGetCamel } from "./client";
import type { AsOfQuality } from "./marketEnvelope";

export type SentimentMode = "close" | "intraday";
export type HeatStockCellStatus = "limit_up" | "broken" | "dropped" | "none";
export type SentimentPercentileField = "zt_count" | "broken_rate" | "promo_1to2";
export type SentimentMetricUnit = "count" | "board" | "ratio" | "pct";
export type SentimentMetricHotterWhen = "high" | "low";
export type SentimentMetricGroup = "breadth" | "money" | "promotion" | "space";
export type SentimentRegimeTone = "cold" | "neutral" | "hot" | "extreme" | "muted";

export interface LadderStock {
  symbol: string;
  name: string;
  streak: number;
  daysSpan: number;
  boardsInWindow: number;
  missingDays: number;
  swL1Name: string | null;
  swL3Name: string | null;
  sealTime: string | null;
  sealFund: number | null;
  breakCount: number | null;
}

interface SentimentCore {
  ztCount: number;
  dtCount: number;
  zbCount: number;
  brokenRate: number | null;
  yztAvgPct: number | null;
  yztAvgOpenPremium: number | null;
  yztN: number;
  promo1to2: number | null;
  promo2to3: number | null;
  maxStreak: number;
}

export interface SentimentKpis extends SentimentCore {
  promo1to2N: number;
  promo1to2Noisy: boolean;
  promo2to3N: number;
  promo2to3Noisy: boolean;
}

export interface LimitUpLadder {
  asOf: string | null;
  asOfPrev: string | null;
  asOfQuality: AsOfQuality;
  source: "local_calc";
  limitsPresent: boolean;
  isPartial: boolean;
  swCoverage: number | null;
  degradedReason: string | null;
  kpis: SentimentKpis | null;
  echelons: Array<{ streak: number; label: string; stocks: LadderStock[] }>;
  asOfLabel: string | null;
  intradayFallback: boolean;
}

export interface SectorLimitUpItem {
  l3Code: string | null;
  l3Name: string | null;
  l1Code: string | null;
  l1Name: string | null;
  boardName: string | null;
  maxStreak: number;
  leaderSymbol: string;
  leaderName: string | null;
  leaderStreak: number;
  ztCount: number;
}

export interface SectorLimitUp {
  asOf: string | null;
  asOfQuality: AsOfQuality;
  source: "local_calc" | "eastmoney_intraday";
  degradedReason: string | null;
  unclassifiedCount: number;
  items: SectorLimitUpItem[];
  asOfLabel: string | null;
}

export interface YesterdayLimitUpItem {
  symbol: string;
  name: string;
  prevStreak: number;
  todayPct: number | null;
  todayOpenPremium: number | null;
  todayStreak: number | null;
  isLu: boolean;
  touched: boolean;
  broken: boolean;
  suspended: boolean;
  missingDays: number;
  swL3Name: string | null;
}

export interface YesterdayLimitUp {
  asOf: string | null;
  asOfPrev: string | null;
  asOfQuality: AsOfQuality;
  source: "local_calc";
  degradedReason: string | null;
  kpis: Record<string, unknown>;
  items: YesterdayLimitUpItem[];
  asOfLabel: string | null;
}

export interface HeatStockCell { status: HeatStockCellStatus; streak: number | null; }

export interface HeatStockRow {
  symbol: string;
  name: string;
  currentStatus: HeatStockCellStatus;
  currentStreak: number;
  maxStreak: number;
  boards: number;
  brokenDays: number;
  lastLimitUp: string | null;
  cells: HeatStockCell[];
}

export interface HeatStockHistory {
  asOf: string | null;
  window: { days: number; start: string | null; end: string | null; samples: number };
  dates: string[];
  minStreak: number;
  total: number;
  truncated: boolean;
  degradedReason: "no_fact_rows" | "facts_gap" | null;
  missingDates: string[];
  rows: HeatStockRow[];
}

export interface SentimentCalendarPoint extends SentimentCore { tradeDate: string; }
export interface SentimentTrendPoint extends SentimentCalendarPoint { promo1to2N: number; promo2to3N: number; }
export type SentimentPulsePoint = SentimentTrendPoint;

export interface SentimentIntradayPoint {
  id: number;
  tradeDate: string;
  capturedAt: string;
  ztCount: number;
  dtCount: number;
  zbCount: number;
  maxStreak: number;
}

export interface SentimentTrendWindow { days: number; from: string | null; to: string | null; samples: number; }

export interface SentimentPercentile {
  field: string;
  sampleCount: number;
  from: string | null;
  to: string | null;
  p0: number | null; p10: number | null; p25: number | null; p50: number | null;
  p75: number | null; p90: number | null; p100: number | null;
}

export interface SentimentTrends {
  asOf: string | null;
  asOfQuality: AsOfQuality;
  window: SentimentTrendWindow;
  series: SentimentTrendPoint[];
  percentile: Partial<Record<SentimentPercentileField, SentimentPercentile>> | null;
  streak: { ztAboveMedianDays: number };
  insufficientHistory: boolean;
}

export const SENTIMENT_METRIC_KEYS = [
  "zt_count", "zb_count", "dt_count", "broken_rate", "yzt_avg_pct",
  "yzt_avg_open_premium", "promo_1to2", "promo_2to3", "max_streak",
] as const;

export type SentimentMetricKey = (typeof SENTIMENT_METRIC_KEYS)[number];
export const isSentimentMetricKey = (value: string | undefined): value is SentimentMetricKey =>
  !!value && (SENTIMENT_METRIC_KEYS as readonly string[]).includes(value);

interface SentimentMetricBase { key: SentimentMetricKey; label: string; unit: SentimentMetricUnit; }
export interface SentimentMetricMeta extends SentimentMetricBase {
  group: SentimentMetricGroup;
  hotterWhen: SentimentMetricHotterWhen;
  caliber: string;
}
export interface SentimentMetricPeer extends SentimentMetricBase {
  latestValue: number | null;
  latestDate: string | null;
  lowSample: boolean;
}

export interface SentimentMetricPoint { tradeDate: string; value: number | null; n: number | null; lowSample: boolean; }
export interface SentimentMetricInterval { low: number; high: number; level: number; n: number; method: "wilson"; }
export interface SentimentMetricSampleGate { field: string | null; minN: number; excludedDays: number; }
export interface SentimentMetricBin { from: number; to: number; count: number; }
export interface SentimentMetricStreak { side: "above" | "below" | null; days: number; median: number | null; }
export interface SentimentRegimeInput { key: string; label: string; value: number | null; percentile: number | null; unit: SentimentMetricUnit; }

interface SentimentRegimeBase { stage: string; label: string; tone: SentimentRegimeTone; days: number; }
export interface SentimentRegimeCurrent extends SentimentRegimeBase { since: string; inputs: SentimentRegimeInput[]; }
export interface SentimentRegimeSegment extends SentimentRegimeBase { from: string; to: string; }
export interface SentimentRegime { version: string; current: SentimentRegimeCurrent | null; segments: SentimentRegimeSegment[]; }

export interface SentimentMetricStats {
  sampleCount: number;
  min: number | null; max: number | null; mean: number | null; median: number | null;
  p10: number | null; p25: number | null; p75: number | null; p90: number | null; std: number | null;
}

export interface SentimentMetricDetail {
  metric: SentimentMetricMeta;
  asOf: string | null;
  asOfQuality: AsOfQuality;
  window: SentimentTrendWindow;
  latest: SentimentMetricPoint | null;
  previous: SentimentMetricPoint | null;
  delta: number | null;
  percentileRank: number | null;
  stats: SentimentMetricStats | null;
  distribution: SentimentMetricBin[];
  streak: SentimentMetricStreak;
  series: SentimentMetricPoint[];
  peers: SentimentMetricPeer[];
  insufficientHistory: boolean;
  latestInterval: SentimentMetricInterval | null;
  sampleGate: SentimentMetricSampleGate | null;
  regime: SentimentRegime | null;
}

export const SENTIMENT_BENCHMARKS = [
  { code: "399006.SZ", label: "创业板指" },
  { code: "000001.SH", label: "上证指数" },
] as const;

export type SentimentBenchmarkCode = (typeof SENTIMENT_BENCHMARKS)[number]["code"];
export interface SentimentBenchmarkPoint { tradeDate: string; close: number | null; pct5d: number | null; }
export interface SentimentComparisonPoint { tradeDate: string; sentimentPct: number | null; indexPct: number | null; indexPct5d: number | null; }
export interface SentimentDivergence { from: string; to: string; days: number; kind: "sentiment_stronger" | "index_stronger"; label: string; }

export interface SentimentPulse {
  asOf: string | null;
  asOfQuality: AsOfQuality;
  window: SentimentTrendWindow;
  series: SentimentPulsePoint[];
  regime: SentimentRegime;
  benchmark: { tsCode: string; name: string; points: SentimentBenchmarkPoint[] };
  comparison: SentimentComparisonPoint[];
  divergence: SentimentDivergence[];
  currentDivergence: SentimentDivergence | null;
}

const PERCENTILE_FIELDS: SentimentPercentileField[] = ["zt_count", "broken_rate", "promo_1to2"];
const modeParam = (mode: SentimentMode): SentimentMode | undefined => (mode === "close" ? undefined : mode);
const normMetricPoint = (p: SentimentMetricPoint): SentimentMetricPoint => ({ ...p, n: p.n ?? null, lowSample: p.lowSample ?? false });

export const fetchLimitUpLadder = (date?: string, lookback = 10, mode: SentimentMode = "close"): Promise<LimitUpLadder> =>
  apiGetCamel<LimitUpLadder>("/api/v1/market/limit-up-ladder", { date, lookback, mode: modeParam(mode) }).then((d) => ({
    ...d, asOfQuality: d.asOfQuality ?? "partial", asOfLabel: d.asOfLabel ?? null, intradayFallback: Boolean(d.intradayFallback),
  }));

export const fetchSectorLimitUp = (date?: string, swL1?: string, mode: SentimentMode = "close"): Promise<SectorLimitUp> =>
  apiGetCamel<SectorLimitUp>("/api/v1/market/sector-limit-up", { date, sw_l1: swL1, mode: modeParam(mode) }).then((d) => ({
    ...d, asOfQuality: d.asOfQuality ?? "partial", asOfLabel: d.asOfLabel ?? null,
    items: d.items.map((s) => ({ ...s, boardName: s.boardName ?? null })),
  }));

export const fetchYesterdayLimitUp = (date?: string, mode: SentimentMode = "close"): Promise<YesterdayLimitUp> =>
  apiGetCamel<YesterdayLimitUp>("/api/v1/market/yesterday-limit-up", { date, mode: modeParam(mode) }, { camelize: { skipKeys: new Set(["kpis"]) } })
    .then((d) => ({ ...d, asOfQuality: d.asOfQuality ?? "partial", asOfLabel: d.asOfLabel ?? null }));

export const fetchLimitUpStockHistory = (days = 20, minStreak = 2): Promise<HeatStockHistory> =>
  apiGetCamel<HeatStockHistory>("/api/v1/market/limit-up/stock-history", { days, min_streak: minStreak });

export const fetchSentimentCalendar = (days = 30): Promise<SentimentCalendarPoint[]> =>
  apiGetCamel<SentimentCalendarPoint[]>("/api/v1/market/sentiment/calendar", { days }).then((pts) =>
    pts.map((p) => ({ ...p, yztAvgOpenPremium: p.yztAvgOpenPremium ?? null, yztN: p.yztN ?? 0 }))
  );

export const fetchSentimentIntraday = (date?: string): Promise<SentimentIntradayPoint[]> =>
  apiGetCamel<SentimentIntradayPoint[]>("/api/v1/market/sentiment/intraday", { date });

export const fetchSentimentTrends = (days = 250): Promise<SentimentTrends> =>
  apiGetCamel<SentimentTrends>("/api/v1/market/sentiment/trends", { days }, { camelize: { dictKeys: new Set(["percentile"]) } }).then((d) => ({
    ...d,
    asOfQuality: d.asOfQuality ?? "partial",
    series: (d.series ?? []).map((p) => ({
      ...p,
      yztAvgPct: p.yztAvgPct ?? null, yztAvgOpenPremium: p.yztAvgOpenPremium ?? null, yztN: p.yztN ?? 0,
      promo1to2N: p.promo1to2N ?? 0, promo2to3: p.promo2to3 ?? null, promo2to3N: p.promo2to3N ?? 0,
    })),
    percentile: d.percentile
      ? Object.fromEntries(PERCENTILE_FIELDS.flatMap((f) => (d.percentile?.[f] ? [[f, d.percentile[f]]] : [])))
      : null,
    streak: { ztAboveMedianDays: d.streak?.ztAboveMedianDays ?? 0 },
    insufficientHistory: d.insufficientHistory ?? true,
  }));

export const fetchSentimentMetric = (metricKey: SentimentMetricKey, days = 250): Promise<SentimentMetricDetail> =>
  apiGetCamel<SentimentMetricDetail>(`/api/v1/market/sentiment/metrics/${metricKey}`, { days }).then((d) => ({
    ...d,
    asOfQuality: d.asOfQuality ?? "partial",
    latest: d.latest ? normMetricPoint(d.latest) : null,
    previous: d.previous ? normMetricPoint(d.previous) : null,
    series: d.series.map(normMetricPoint),
    peers: d.peers.map((p) => ({ ...p, lowSample: p.lowSample ?? false })),
    latestInterval: d.latestInterval ?? null, sampleGate: d.sampleGate ?? null, regime: d.regime ?? null,
  }));

export const fetchSentimentPulse = (days = 60, benchmark: SentimentBenchmarkCode = "399006.SZ"): Promise<SentimentPulse> =>
  apiGetCamel<SentimentPulse>("/api/v1/market/sentiment/pulse", { days, benchmark }).then((d) => ({
    ...d, asOfQuality: d.asOfQuality ?? "partial",
  }));
