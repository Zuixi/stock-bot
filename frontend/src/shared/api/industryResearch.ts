import { apiGet, apiPost } from "./client";

// ── Backend payloads (snake_case) ─────────────────────────────────────

export interface BackendMetricDelta {
  pct: number | null;
  direction: "up" | "down" | "flat";
  label: string;
}

export interface BackendMetricLatest {
  metric_key: string;
  name: string;
  value: number | null;
  unit: string | null;
  tier: string;
  source: string | null;
  freq: string | null;
  period: string | null;
  // 四徽章（spec §S1.2）：as_of 是 PIT 实际可得日，as_of_source 标注它来自
  // published_at（真 PIT）还是回退的 period（"发布即连续可得"的行情序列）
  as_of: string | null;
  as_of_source: "published_at" | "period" | null;
  published_at: string | null;
  caliber_version: string | null;
  caliber_version_registered: string | null;
  scope_key: string | null;
  delta: BackendMetricDelta | null;
  warn: string | null;
  warn_severity: string | null;
  spark: number[] | null;
  description: string;
  // 缺数语义（Ruling 61）：取值来自该行 `extra.missing_reason`；`coverage` 是覆盖率徽章。
  // 后端 `MetricLatestOut` 一直有这两个字段，此前前端类型未声明 ⇒ 被静默丢弃，
  // 消费端只能看到 `value=null`，分不清"源侧滞后"与"真缺数"。
  missing_reason: string | null;
  coverage: number | null;
}

/** 通用读面 `GET /api/v1/metrics/series`（spec §S1.2）：窗口内升序序列 + 四徽章 */
export interface BackendMetricSeries {
  scope_key: string;
  metric_key: string;
  name: string;
  unit: string | null;
  tier: string;
  freq: string;
  source: string | null;
  source_mismatch: boolean;
  caliber_version: string | null;
  caliber_version_registered: string | null;
  range: string;
  period_from: string | null;
  limit: number;
  truncated: boolean;
  points: {
    period: string;
    value: number | null;
    source: string;
    freq: string;
    as_of: string | null;
    as_of_source: "published_at" | "period" | null;
    published_at: string | null;
    caliber_version: string | null;
    missing_reason: string | null;
    coverage: number | null;
  }[];
}

export interface BackendReference {
  label: string;
  value: number;
  note: string | null;
  effective_from: string;
}

export interface BackendTrendSeries {
  periods: string[];
  series: Record<string, (number | null)[]>;
  reference: BackendReference | null;
}

export interface BackendPhase {
  key: string;
  label: string;
  desc: string;
  active: boolean;
}

export interface BackendPositionSlice {
  name: string;
  role: string;
  desc: string;
  pct: number;
  color: string;
}

export interface BackendSignal {
  signal_type: string;
  phase: string | null;
  effective_date: string;
  reason: string | null;
  positions: BackendPositionSlice[];
}

export interface BackendCycle {
  phase: string;
  phase_index: number;
  phases: BackendPhase[];
  reasons: string[];
  basis: Record<string, unknown>;
}

export interface BackendDashboard {
  industry: {
    key: string;
    name: string;
    description: string;
    sw_l3_codes: string[];
  };
  as_of: string;
  data_source: string;
  strip: BackendMetricLatest[];
  quick_view: BackendMetricLatest[];
  trends: Record<string, BackendTrendSeries>;
  cycle: BackendCycle;
  signal: BackendSignal;
  signal_history: BackendSignal[];
}

export interface BackendIndustrySummary {
  key: string;
  name: string;
  description: string;
  sw_l3_codes: string[];
  metric_total: number;
  metric_with_data: number;
  coverage: Record<string, boolean>;
  last_period: string | null;
  phase: string | null;
  signal_type: string | null;
  signal_date: string | null;
}

export interface BackendCompanyColumn {
  key: string;
  label: string;
  unit: string | null;
  numeric: boolean;
  tier: string | null;
}

export interface BackendCompanyRow {
  symbol: string;
  name: string;
  latest_price: number | null;
  total_mv_yi: number | null;
  pe_ttm: number | null;
  pb: number | null;
  has_company_data: boolean;
  metrics: Record<string, number | null>;
}

export interface BackendIndustryCompanies {
  industry: {
    key: string;
    name: string;
    description: string;
    sw_l3_codes: string[];
  };
  columns: BackendCompanyColumn[];
  rows: BackendCompanyRow[];
}

export interface BackendSecurityDailyPoint {
  trade_date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  pre_close: number | null;
  volume: number | null;
  amount: number | null;
}

export interface BackendSecuritySeries {
  ts_code: string;
  name: string | null;
  latest: BackendSecurityDailyPoint | null;
  change_pct: number | null;
  series: BackendSecurityDailyPoint[];
}

export interface BackendIndustrySecurities {
  type: "etf" | "cb";
  codes: BackendSecuritySeries[];
}

// ── 知识库（P6）：payload 透传（后端 JSONB 内容行，形状见 industry_knowledge_seed） ──

export interface KnowledgeOrg {
  name: string;
  group: string; // 官方 | 协会 | 数据平台 | 期货
  tier: string;  // SourceBadge 权威性层级（official/highfreq/...）
  desc: string;
  urls: string[];
}

export interface KnowledgePrinciple {
  title: string;
  items: string[];
}

export interface MindmapNode {
  name: string;
  children?: MindmapNode[];
}

export interface IndustryKnowledge {
  org: KnowledgeOrg[];
  principle: KnowledgePrinciple | null;
  mindmap: MindmapNode | null;
}

// ── UI models (camelCase) ─────────────────────────────────────────────

export interface MetricDelta {
  pct: number | null;
  direction: "up" | "down" | "flat";
  label: string;
}

export type AsOfSource = "published_at" | "period";

export interface MetricLatest {
  metricKey: string;
  name: string;
  value: number | null;
  unit: string | null;
  tier: string;
  source: string | null;
  freq: string | null;
  period: string | null;
  /** PIT 实际可得日（Asia/Shanghai 日历日）；period 回退时 asOfSource === "period" */
  asOf: string | null;
  asOfSource: AsOfSource | null;
  publishedAt: string | null;
  caliberVersion: string | null;
  caliberVersionRegistered: string | null;
  scopeKey: string | null;
  delta: MetricDelta | null;
  warn: string | null;
  warnSeverity: string | null;
  spark: number[] | null;
  description: string;
  /** `extra.missing_reason` 缺数原因码；无缺口/未登记时为 `null`（见 Ruling 61）。 */
  missingReason: string | null;
  /** 覆盖率徽章（`coverage` → `weight_coverage` → `member_coverage` 取首个数值）。 */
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

export interface MetricSeries {
  scopeKey: string;
  metricKey: string;
  name: string;
  unit: string | null;
  tier: string;
  freq: string;
  source: string | null;
  sourceMismatch: boolean;
  caliberVersion: string | null;
  caliberVersionRegistered: string | null;
  range: string;
  periodFrom: string | null;
  limit: number;
  truncated: boolean;
  points: MetricSeriesPoint[];
}

export interface Reference {
  label: string;
  value: number;
  note: string | null;
  effectiveFrom: string;
}

export interface TrendSeries {
  periods: string[];
  series: Record<string, (number | null)[]>;
  reference: Reference | null;
}

export interface Phase {
  key: string;
  label: string;
  desc: string;
  active: boolean;
}

export interface PositionSlice {
  name: string;
  role: string;
  desc: string;
  pct: number;
  color: string;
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

export interface Dashboard {
  industry: { key: string; name: string; description: string; swL3Codes: string[] };
  asOf: string;
  dataSource: string;
  strip: MetricLatest[];
  quickView: MetricLatest[];
  trends: Record<string, TrendSeries>;
  cycle: Cycle;
  signal: Signal;
  signalHistory: Signal[];
}

export interface IndustrySummary {
  key: string;
  name: string;
  description: string;
  swL3Codes: string[];
  metricTotal: number;
  metricWithData: number;
  lastPeriod: string | null;
  phase: string | null;
  signalType: string | null;
  signalDate: string | null;
}

export interface CompanyColumn {
  key: string;
  label: string;
  unit: string | null;
  numeric: boolean;
  tier: string | null;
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

export interface IndustryCompanies {
  industry: { key: string; name: string; description: string; swL3Codes: string[] };
  columns: CompanyColumn[];
  rows: CompanyRow[];
}

export interface SecurityDailyPoint {
  tradeDate: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  preClose: number | null;
  volume: number | null;
  amount: number | null;
}

export interface SecuritySeries {
  tsCode: string;
  name: string | null;
  latest: SecurityDailyPoint | null;
  changePct: number | null;
  series: SecurityDailyPoint[];
}

export interface IndustrySecurities {
  type: "etf" | "cb";
  codes: SecuritySeries[];
}

// ── Mappers ───────────────────────────────────────────────────────────

function mapMetricLatest(m: BackendMetricLatest): MetricLatest {
  return {
    metricKey: m.metric_key,
    name: m.name,
    value: m.value,
    unit: m.unit,
    tier: m.tier,
    source: m.source,
    freq: m.freq,
    period: m.period,
    asOf: m.as_of,
    asOfSource: m.as_of_source,
    publishedAt: m.published_at,
    caliberVersion: m.caliber_version,
    caliberVersionRegistered: m.caliber_version_registered,
    scopeKey: m.scope_key,
    delta: m.delta ? { pct: m.delta.pct, direction: m.delta.direction, label: m.delta.label } : null,
    warn: m.warn,
    warnSeverity: m.warn_severity,
    spark: m.spark,
    description: m.description,
    missingReason: m.missing_reason ?? null,
    coverage: m.coverage ?? null,
  };
}

function mapMetricSeries(s: BackendMetricSeries): MetricSeries {
  return {
    scopeKey: s.scope_key,
    metricKey: s.metric_key,
    name: s.name,
    unit: s.unit,
    tier: s.tier,
    freq: s.freq,
    source: s.source,
    sourceMismatch: s.source_mismatch,
    caliberVersion: s.caliber_version,
    caliberVersionRegistered: s.caliber_version_registered,
    range: s.range,
    periodFrom: s.period_from,
    limit: s.limit,
    truncated: s.truncated,
    points: s.points.map((p) => ({
      period: p.period,
      value: p.value,
      source: p.source,
      freq: p.freq,
      asOf: p.as_of,
      asOfSource: p.as_of_source,
      publishedAt: p.published_at,
      caliberVersion: p.caliber_version,
      missingReason: p.missing_reason,
      coverage: p.coverage,
    })),
  };
}

function mapTrendSeries(t: BackendTrendSeries): TrendSeries {
  return {
    periods: t.periods,
    series: t.series,
    reference: t.reference
      ? {
          label: t.reference.label,
          value: t.reference.value,
          note: t.reference.note,
          effectiveFrom: t.reference.effective_from,
        }
      : null,
  };
}

function mapSignal(s: BackendSignal): Signal {
  return {
    signalType: s.signal_type,
    phase: s.phase,
    effectiveDate: s.effective_date,
    reason: s.reason,
    positions: s.positions,
  };
}

function mapDashboard(d: BackendDashboard): Dashboard {
  return {
    industry: {
      key: d.industry.key,
      name: d.industry.name,
      description: d.industry.description,
      swL3Codes: d.industry.sw_l3_codes,
    },
    asOf: d.as_of,
    dataSource: d.data_source,
    strip: d.strip.map(mapMetricLatest),
    quickView: d.quick_view.map(mapMetricLatest),
    trends: Object.fromEntries(
      Object.entries(d.trends).map(([k, v]) => [k, mapTrendSeries(v)])
    ),
    cycle: {
      phase: d.cycle.phase,
      phaseIndex: d.cycle.phase_index,
      phases: d.cycle.phases,
      reasons: d.cycle.reasons,
      basis: d.cycle.basis,
    },
    signal: mapSignal(d.signal),
    signalHistory: d.signal_history.map(mapSignal),
  };
}

function mapCompanyRow(r: BackendCompanyRow): CompanyRow {
  return {
    symbol: r.symbol,
    name: r.name,
    latestPrice: r.latest_price,
    totalMvYi: r.total_mv_yi,
    peTtm: r.pe_ttm,
    pb: r.pb,
    hasCompanyData: r.has_company_data,
    metrics: r.metrics,
  };
}

function mapIndustryCompanies(c: BackendIndustryCompanies): IndustryCompanies {
  return {
    industry: {
      key: c.industry.key,
      name: c.industry.name,
      description: c.industry.description,
      swL3Codes: c.industry.sw_l3_codes,
    },
    columns: c.columns.map((col) => ({
      key: col.key,
      label: col.label,
      unit: col.unit,
      numeric: col.numeric,
      tier: col.tier,
    })),
    rows: c.rows.map(mapCompanyRow),
  };
}

function mapSecurityPoint(p: BackendSecurityDailyPoint): SecurityDailyPoint {
  return {
    tradeDate: p.trade_date,
    open: p.open,
    high: p.high,
    low: p.low,
    close: p.close,
    preClose: p.pre_close,
    volume: p.volume,
    amount: p.amount,
  };
}

function mapIndustrySecurities(s: BackendIndustrySecurities): IndustrySecurities {
  return {
    type: s.type,
    codes: s.codes.map((c) => ({
      tsCode: c.ts_code,
      name: c.name,
      latest: c.latest ? mapSecurityPoint(c.latest) : null,
      changePct: c.change_pct,
      series: c.series.map(mapSecurityPoint),
    })),
  };
}

// ── Fetchers ──────────────────────────────────────────────────────────

/** 通用读面：跨 scope 每指标最新值 + 四徽章（spec §S1.2，registry 即白名单） */
export function fetchMetricLatest(
  scopeKeys: string[],
  metricKeys?: string[]
): Promise<MetricLatest[]> {
  const params = new URLSearchParams();
  scopeKeys.forEach((k) => params.append("scope_keys", k));
  metricKeys?.forEach((k) => params.append("metric_keys", k));
  return apiGet<BackendMetricLatest[]>(`/api/v1/metrics/latest?${params.toString()}`).then((rows) =>
    rows.map(mapMetricLatest)
  );
}

/** 通用读面：一个 scope+metric 的窗口内升序序列（range 如 30d / 3m / 1y / all） */
export function fetchMetricSeries(
  scopeKey: string,
  metricKey: string,
  range = "1y"
): Promise<MetricSeries> {
  const params = new URLSearchParams({ scope_key: scopeKey, metric_key: metricKey, range });
  return apiGet<BackendMetricSeries>(`/api/v1/metrics/series?${params.toString()}`).then(
    mapMetricSeries
  );
}

export function fetchIndustries(): Promise<IndustrySummary[]> {
  return apiGet<BackendIndustrySummary[]>("/api/v1/industries").then((rows) =>
    rows.map((r) => ({
      key: r.key,
      name: r.name,
      description: r.description,
      swL3Codes: r.sw_l3_codes,
      metricTotal: r.metric_total,
      metricWithData: r.metric_with_data,
      lastPeriod: r.last_period,
      phase: r.phase,
      signalType: r.signal_type,
      signalDate: r.signal_date,
    }))
  );
}

export function fetchIndustryDashboard(industryKey: string): Promise<Dashboard> {
  return apiGet<BackendDashboard>(`/api/v1/industries/${industryKey}/dashboard`).then(mapDashboard);
}

export function fetchIndustryCompanies(industryKey: string): Promise<IndustryCompanies> {
  return apiGet<BackendIndustryCompanies>(`/api/v1/industries/${industryKey}/companies`).then(
    mapIndustryCompanies
  );
}

export function fetchIndustrySecurities(
  industryKey: string,
  type: "etf" | "cb"
): Promise<IndustrySecurities> {
  return apiGet<BackendIndustrySecurities>(
    `/api/v1/industries/${industryKey}/securities?type=${type}`
  ).then(mapIndustrySecurities);
}

export function fetchIndustryKnowledge(industryKey: string): Promise<IndustryKnowledge> {
  // payload 为后端内容表透传（字段名与 UI 模型一致），无需 mapper
  return apiGet<IndustryKnowledge>(`/api/v1/industries/${industryKey}/knowledge`);
}

export function triggerFetchSecurities(
  industryKey: string,
  backfillDays?: number
): Promise<{ id: string; status: string }> {
  return apiPost("/api/v1/tasks/fetch-securities", {
    industry_key: industryKey,
    ...(backfillDays ? { backfill_days: backfillDays } : {}),
  });
}

export function triggerFetchIndustryMetrics(
  industryKey: string,
  source?: "mock" | "akshare"
): Promise<{ id: string; status: string }> {
  return apiPost("/api/v1/tasks/fetch-industry-metrics", {
    industry_key: industryKey,
    ...(source ? { source } : {}),
  });
}
