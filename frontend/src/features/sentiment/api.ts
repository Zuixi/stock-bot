import { apiGet, apiGetCamel, camelizeKeys } from "@/shared/api/client";
import type { MetricLatest, MetricSeries } from "@/shared/api/industryResearch";
import type { SentimentTrends } from "@/shared/api/limitUp";
import { normalizeRegime, type MarketRegime } from "@/shared/api/regime";

const COMPOSITE_PATH = "/api/v1/market/sentiment/composite";

interface BackendWithheldLeg { key?: string; weight?: number; late_arrival?: boolean; reason?: string | null }
interface BackendWithheld {
  as_of?: string; leg_count?: number; total_legs?: number; effective_weight?: number | null;
  min_effective_weight?: number; missing?: BackendWithheldLeg[] | null; missing_reason?: string | null;
}
interface BackendComposite {
  as_of?: string | null; value?: number | null; window?: number | null; sample_count?: number | null;
  percentile?: number | null; insufficient_history?: boolean | null; legs?: string[] | null;
  leg_count?: number | null; total_legs?: number | null; effective_weight?: number | null;
  min_effective_weight?: number | null; caliber_version?: string | null; expected_as_of?: string | null;
  lag_trading_days?: number | null; stale?: boolean | null; provisional?: boolean | null;
  latest_withheld?: BackendWithheld | null;
}

export interface SentimentCompositeWithheldLeg {
  key: string; weight: number; lateArrival: boolean; reason: string | null;
}
export interface SentimentCompositeWithheld {
  asOf: string; legCount: number; totalLegs: number; effectiveWeight: number | null;
  minEffectiveWeight: number; missing: SentimentCompositeWithheldLeg[] | null; missingReason: string | null;
}
export interface SentimentComposite {
  asOf: string | null; value: number | null; window: number | null; sampleCount: number | null;
  percentile: number | null; insufficientHistory: boolean; legs: string[]; legCount: number | null;
  totalLegs: number | null; effectiveWeight: number | null; minEffectiveWeight: number | null;
  caliberVersion: string | null; expectedAsOf: string | null; lagTradingDays: number | null;
  stale: boolean | null; provisional: boolean | null; latestWithheld: SentimentCompositeWithheld | null;
}

export interface ClockTrailPoint {
  period: string;
  value: number;
  momentum20d: number | null;
}

export interface SentimentPillar {
  key: string;
  label: string;
  weight: number;
  effectiveWeight: number;
  score: number | null;
  contribution: number | null;
  participatingCount: number;
  totalCount: number;
  metricKeys: string[];
}

export interface ExtremeSignal {
  scope: "market" | "sector" | "stock";
  key: string;
  label: string;
  value: number;
  percentile: number;
  direction: "extreme_hot" | "extreme_cold";
  asOf: string | null;
  detail: string;
}

export interface TurningPointSignal {
  scope: "market" | "sector" | "stock";
  key: string;
  label: string;
  pattern: string;
  tone: "warming" | "cooling" | "hot" | "cold";
  asOf: string | null;
  detail: string;
}

export interface BacktestEvent {
  triggerDate: string;
  reading: string;
  forwardReturnPct: number | null;
}

export interface BacktestHorizon {
  horizonDays: number;
  sampleCount: number;
  winRate: number | null;
  medianReturnPct: number | null;
  meanReturnPct: number | null;
  p05ReturnPct: number | null;
  p95ReturnPct: number | null;
  payoffRatio: number | null;
  bins: number[];
  binLabels: string[];
  recentEvents: BacktestEvent[];
}

export interface BacktestScenario {
  key: string;
  label: string;
  description: string;
  horizons: BacktestHorizon[];
}

export interface LeadingIndicator {
  metricKey: string;
  label: string;
  group: string;
  direction: number;
  ic5d: number | null;
  ic10d: number | null;
  ic20d: number | null;
  sampleCount: number;
  leadTag: string;
}

export interface BenchmarkPoint {
  period: string;
  close: number | null;
}

export interface SentimentAnalytics {
  asOf: string | null;
  caliberVersion: string | null;
  benchmarkCode: string;
  benchmarkName: string;
  delta5d: number | null;
  delta20d: number | null;
  dispersion: number | null;
  clockTrail: ClockTrailPoint[];
  pillars: SentimentPillar[];
  extremes: ExtremeSignal[];
  turningPoints: TurningPointSignal[];
  backtests: BacktestScenario[];
  leadingIndicators: LeadingIndicator[];
  benchmarkSeries: BenchmarkPoint[];
  notes: string[];
}

export interface SectorSentimentItem {
  industryCode: string;
  industryName: string;
  asOf: string | null;
  memberCount: number;
  score: number | null;
  amountSharePct: number | null;
  amountSharePctile: number | null;
  advanceRatio: number | null;
  aboveMa20Ratio: number | null;
  avgTurnoverRate: number | null;
  pctChgAvg: number | null;
  peTtmMedian: number | null;
  regimeTag: string;
  turningSignal: string | null;
}

export interface SectorSentimentList {
  asOf: string | null;
  windowDays: number;
  top5ConcentrationPct: number | null;
  items: SectorSentimentItem[];
}

export interface SectorSentimentPoint {
  tradeDate: string;
  score: number | null;
  amountSharePct: number | null;
  advanceRatio: number | null;
  aboveMa20Ratio: number | null;
  avgTurnoverRate: number | null;
  pctChgAvg: number | null;
}

export interface SectorStockSignal {
  symbol: string;
  name: string;
  score: number | null;
  pctChg: number | null;
  turnoverRate: number | null;
  volumeRatio: number | null;
  turningSignal: string | null;
}

export interface SectorSentimentDetail {
  summary: SectorSentimentItem;
  series: SectorSentimentPoint[];
  topStocks: SectorStockSignal[];
}

export interface StockSentimentPoint {
  tradeDate: string;
  score: number | null;
  close: number | null;
  pctChg: number | null;
  turnoverRate: number | null;
  volumeRatio: number | null;
  amount: number | null;
}

export interface TripleAlignment {
  marketScore: number | null;
  sectorCode: string | null;
  sectorName: string | null;
  sectorScore: number | null;
  stockScore: number | null;
  vsSectorSpread: number | null;
  summary: string;
}

export interface StockSentimentDetail {
  symbol: string;
  name: string;
  asOf: string | null;
  score: number | null;
  regimeTag: string;
  turnoverRate: number | null;
  turnoverPctile: number | null;
  volumeRatio: number | null;
  peTtm: number | null;
  pePctile: number | null;
  pctChg20d: number | null;
  turningSignal: string | null;
  triple: TripleAlignment;
  series: StockSentimentPoint[];
}

function mapWithheld(b?: BackendWithheld | null): SentimentCompositeWithheld | null {
  if (!b?.as_of) return null;
  const missing = Array.isArray(b.missing)
    ? b.missing.filter((m): m is BackendWithheldLeg => typeof m?.key === "string").map((m) => ({
        key: m.key as string,
        weight: typeof m.weight === "number" ? m.weight : 0,
        lateArrival: Boolean(m.late_arrival),
        reason: typeof m.reason === "string" ? m.reason : null,
      }))
    : null;
  return {
    asOf: b.as_of,
    legCount: typeof b.leg_count === "number" ? b.leg_count : 0,
    totalLegs: typeof b.total_legs === "number" ? b.total_legs : 0,
    effectiveWeight: b.effective_weight ?? null,
    minEffectiveWeight: typeof b.min_effective_weight === "number" ? b.min_effective_weight : 0.8,
    missing,
    missingReason: typeof b.missing_reason === "string" ? b.missing_reason : null,
  };
}

function mapComposite(b: BackendComposite): SentimentComposite {
  const legs = Array.isArray(b.legs) ? b.legs.filter((k): k is string => typeof k === "string") : [];
  return {
    asOf: b.as_of ?? null,
    value: b.value ?? null,
    window: b.window ?? null,
    sampleCount: b.sample_count ?? null,
    percentile: b.percentile ?? null,
    insufficientHistory: Boolean(b.insufficient_history),
    legs,
    legCount: b.leg_count ?? (legs.length > 0 ? legs.length : null),
    totalLegs: b.total_legs ?? null,
    effectiveWeight: b.effective_weight ?? null,
    minEffectiveWeight: b.min_effective_weight ?? null,
    caliberVersion: b.caliber_version ?? null,
    expectedAsOf: b.expected_as_of ?? null,
    lagTradingDays: b.lag_trading_days ?? null,
    stale: b.stale ?? null,
    provisional: b.provisional ?? null,
    latestWithheld: mapWithheld(b.latest_withheld),
  };
}

export interface SentimentBootstrap {
  composite: SentimentComposite;
  metrics: MetricLatest[];
  compositeSeries: MetricSeries;
  trends: SentimentTrends;
  analytics: SentimentAnalytics;
  regime: MarketRegime;
}

interface BackendBootstrap {
  composite: BackendComposite;
  metrics: unknown[];
  composite_series: unknown;
  trends: unknown;
  analytics: unknown;
  regime: unknown;
}

const BOOTSTRAP_STORAGE_KEY = "stockbot:sentiment:bootstrap:v1";
const BOOTSTRAP_LOCAL_TTL_MS = 6 * 60 * 60_000;

export function readBootstrapSnapshot(): SentimentBootstrap | null {
  try {
    const raw = window.localStorage.getItem(BOOTSTRAP_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { savedAt?: number; data?: SentimentBootstrap };
    if (!parsed?.savedAt || !parsed.data || Date.now() - parsed.savedAt > BOOTSTRAP_LOCAL_TTL_MS) {
      return null;
    }
    return parsed.data;
  } catch {
    return null;
  }
}

export function writeBootstrapSnapshot(data: SentimentBootstrap): void {
  try {
    window.localStorage.setItem(
      BOOTSTRAP_STORAGE_KEY,
      JSON.stringify({ savedAt: Date.now(), data }),
    );
  } catch {
    // Ignore storage quota / private mode errors.
  }
}

export function fetchSentimentBootstrap(): Promise<SentimentBootstrap> {
  return apiGet<BackendBootstrap>("/api/v1/market/sentiment/bootstrap").then((b) => ({
    composite: mapComposite(b.composite ?? {}),
    metrics: camelizeKeys<MetricLatest[]>(b.metrics ?? []).map((m) => ({
      ...m,
      missingReason: m.missingReason ?? null,
      coverage: m.coverage ?? null,
    })),
    compositeSeries: camelizeKeys<MetricSeries>(b.composite_series),
    trends: camelizeKeys<SentimentTrends>(b.trends, { dictKeys: new Set(["percentile"]) }),
    analytics: camelizeKeys<SentimentAnalytics>(b.analytics),
    regime: normalizeRegime(b.regime),
  }));
}

export function fetchSentimentComposite(): Promise<SentimentComposite> {
  return apiGet<BackendComposite>(COMPOSITE_PATH).then(mapComposite);
}

export const fetchSentimentAnalytics = (
  days = 250,
  benchmark = "000300.SH",
): Promise<SentimentAnalytics> =>
  apiGetCamel<SentimentAnalytics>("/api/v1/market/sentiment/analytics", { days, benchmark });

export const fetchSectorSentiments = (days = 120): Promise<SectorSentimentList> =>
  apiGetCamel<SectorSentimentList>("/api/v1/market/sentiment/sectors", { days });

export const fetchSectorSentimentDetail = (
  industryCode: string,
  days = 120,
): Promise<SectorSentimentDetail> =>
  apiGetCamel<SectorSentimentDetail>(`/api/v1/market/sentiment/sectors/${industryCode}`, { days });

export const fetchStockSentimentDetail = (
  symbol: string,
  days = 120,
): Promise<StockSentimentDetail> =>
  apiGetCamel<StockSentimentDetail>(`/api/v1/market/sentiment/stocks/${symbol}`, { days });
