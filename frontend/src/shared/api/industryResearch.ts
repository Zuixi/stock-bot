import { apiGet, apiGetCamel, apiPost } from "./client";

export type AsOfSource = "published_at" | "period";
export interface KnowledgeOrg { name: string; group: string; tier: string; desc: string; urls: string[]; }
export interface KnowledgePrinciple { title: string; items: string[]; }
export interface MindmapNode { name: string; children?: MindmapNode[]; }
export interface IndustryKnowledge { org: KnowledgeOrg[]; principle: KnowledgePrinciple | null; mindmap: MindmapNode | null; }
export interface MetricDelta { pct: number | null; direction: "up" | "down" | "flat"; label: string; }
export interface Reference { label: string; value: number; note: string | null; effectiveFrom: string; }
export interface TrendSeries { periods: string[]; series: Record<string, (number | null)[]>; reference: Reference | null; }
export interface Phase { key: string; label: string; desc: string; active: boolean; }
export interface PositionSlice { name: string; role: string; desc: string; pct: number; color: string; }
export interface CompanyColumn { key: string; label: string; unit: string | null; numeric: boolean; tier: string | null; }

interface MetricCaliberBase {
  metricKey: string;
  name: string;
  unit: string | null;
  tier: string;
  source: string | null;
  caliberVersion: string | null;
  caliberVersionRegistered: string | null;
}

export interface MetricLatest extends MetricCaliberBase {
  value: number | null;
  freq: string | null;
  period: string | null;
  asOf: string | null;
  asOfSource: AsOfSource | null;
  publishedAt: string | null;
  scopeKey: string | null;
  delta: MetricDelta | null;
  warn: string | null;
  warnSeverity: string | null;
  spark: number[] | null;
  description: string;
  missingReason: string | null;
  coverage: number | null;
}

export interface MetricSeriesPoint {
  period: string;
  value: number | null;
  source: string;
  freq: string;
  asOf: string | null;
  asOfSource: AsOfSource | null;
  publishedAt: string | null;
  caliberVersion: string | null;
  /** 缺数原因码（Ruling 61）：NULL 点自带原因，否则前端只看到断点。 */
  missingReason: string | null;
  coverage: number | null;
}

export interface MetricSeries extends MetricCaliberBase {
  scopeKey: string;
  freq: string;
  sourceMismatch: boolean;
  range: string;
  periodFrom: string | null;
  limit: number;
  truncated: boolean;
  points: MetricSeriesPoint[];
}

export interface Signal {
  signalType: string;
  phase: string | null;
  effectiveDate: string;
  reason: string | null;
  positions: PositionSlice[];
}

export interface Cycle {
  phase: string;
  phaseIndex: number;
  phases: Phase[];
  reasons: string[];
  basis: Record<string, unknown>;
}

interface IndustryMeta { key: string; name: string; description: string; swL3Codes: string[]; }

export interface Dashboard {
  industry: IndustryMeta;
  asOf: string;
  dataSource: string;
  strip: MetricLatest[];
  quickView: MetricLatest[];
  trends: Record<string, TrendSeries>;
  cycle: Cycle;
  signal: Signal;
  signalHistory: Signal[];
}

export interface IndustrySummary extends IndustryMeta {
  metricTotal: number;
  metricWithData: number;
  lastPeriod: string | null;
  phase: string | null;
  signalType: string | null;
  signalDate: string | null;
}

export interface CompanyRow {
  symbol: string;
  name: string;
  latestPrice: number | null;
  totalMvYi: number | null;
  peTtm: number | null;
  pb: number | null;
  hasCompanyData: boolean;
  metrics: Record<string, number | null>;
}

export interface IndustryCompanies { industry: IndustryMeta; columns: CompanyColumn[]; rows: CompanyRow[]; }

export interface SecurityDailyPoint {
  tradeDate: string;
  open: number | null; high: number | null; low: number | null; close: number | null; preClose: number | null;
  volume: number | null; amount: number | null;
}

export interface SecuritySeries {
  tsCode: string;
  name: string | null;
  latest: SecurityDailyPoint | null;
  changePct: number | null;
  series: SecurityDailyPoint[];
}

export interface IndustrySecurities { type: "etf" | "cb"; codes: SecuritySeries[]; }

const normMetricLatest = (m: MetricLatest): MetricLatest => ({
  ...m, missingReason: m.missingReason ?? null, coverage: m.coverage ?? null,
});

export function fetchMetricLatest(scopeKeys: string[], metricKeys?: string[]): Promise<MetricLatest[]> {
  const params = new URLSearchParams();
  scopeKeys.forEach((k) => params.append("scope_keys", k));
  metricKeys?.forEach((k) => params.append("metric_keys", k));
  return apiGetCamel<MetricLatest[]>(`/api/v1/metrics/latest?${params.toString()}`).then((r) => r.map(normMetricLatest));
}

export const fetchMetricSeries = (scopeKey: string, metricKey: string, range = "1y"): Promise<MetricSeries> =>
  apiGetCamel<MetricSeries>(`/api/v1/metrics/series?${new URLSearchParams({ scope_key: scopeKey, metric_key: metricKey, range })}`);

export const fetchIndustries = (): Promise<IndustrySummary[]> => apiGetCamel<IndustrySummary[]>("/api/v1/industries");

export const fetchIndustryDashboard = (industryKey: string): Promise<Dashboard> =>
  apiGetCamel<Dashboard>(`/api/v1/industries/${industryKey}/dashboard`, undefined, {
    camelize: { dictKeys: new Set(["trends"]), skipKeys: new Set(["series", "basis"]) },
  }).then((d) => ({ ...d, strip: d.strip.map(normMetricLatest), quickView: d.quickView.map(normMetricLatest) }));

export const fetchIndustryCompanies = (industryKey: string): Promise<IndustryCompanies> =>
  apiGetCamel<IndustryCompanies>(`/api/v1/industries/${industryKey}/companies`, undefined, {
    camelize: { skipKeys: new Set(["metrics"]) },
  });

export const fetchIndustrySecurities = (industryKey: string, type: "etf" | "cb"): Promise<IndustrySecurities> =>
  apiGetCamel<IndustrySecurities>(`/api/v1/industries/${industryKey}/securities?type=${type}`);

export const fetchIndustryKnowledge = (industryKey: string): Promise<IndustryKnowledge> =>
  apiGet<IndustryKnowledge>(`/api/v1/industries/${industryKey}/knowledge`);

export const triggerFetchSecurities = (industryKey: string, backfillDays?: number): Promise<{ id: string; status: string }> =>
  apiPost("/api/v1/tasks/fetch-securities", { industry_key: industryKey, ...(backfillDays ? { backfill_days: backfillDays } : {}) });

export const triggerFetchIndustryMetrics = (industryKey: string, source?: "mock" | "akshare"): Promise<{ id: string; status: string }> =>
  apiPost("/api/v1/tasks/fetch-industry-metrics", { industry_key: industryKey, ...(source ? { source } : {}) });
