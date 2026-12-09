import { request } from "@/shared/api/client";

export type RiskDataSource = "portfolio" | "watchlist";
export type GlidepathTierLevel = "normal" | "warn" | "defense" | "halt";
export type RiskSeverity = "crit" | "warn";

export interface RiskPositionRecord {
  id?: string;
  symbol: string;
  name?: string | null;
  shares: number;
  cost_price: number;
  fixed_stop_pct: number;
  atr_multiplier: number;
  custom_stop_price: number | null;
  notes?: string | null;
  updated_at?: string | null;
}

export interface RiskPortfolioOut {
  id: string | null;
  name: string;
  cash: number;
  peak_nav: number | null;
  positions: RiskPositionRecord[];
}

export interface RiskPositionUpsertIn {
  symbol: string;
  shares: number;
  cost_price: number;
  fixed_stop_pct?: number;
  atr_multiplier?: number;
  custom_stop_price?: number | null;
  notes?: string | null;
}

export interface RiskPositionPatchIn {
  shares?: number;
  cost_price?: number;
  fixed_stop_pct?: number;
  atr_multiplier?: number;
  custom_stop_price?: number | null;
  notes?: string | null;
}

export interface RiskDashboardOut {
  as_of: string | null;
  requested_source: RiskDataSource;
  effective_source: RiskDataSource | "empty";
  window_days: number;
  sample_days: number;
  portfolio_meta: {
    id: string | null;
    name: string;
    total_nav: number;
    market_value: number;
    cash: number;
    position_pct: number;
    peak_nav: number | null;
    current_drawdown_pct: number;
    recovery_needed_pct: number;
    position_count: number;
  };
  glidepath: {
    current_tier: GlidepathTierLevel;
    current_tier_label: string;
    max_position_pct: number;
    single_cap_pct: number;
    overweight_pct: number;
    tiers: Array<{
      level: GlidepathTierLevel;
      label: string;
      min_dd: number;
      max_dd: number;
      max_pos_pct: number;
      single_cap_pct: number;
      atr_mult_override: number | null;
      desc: string;
    }>;
  };
  kpis: {
    risk_budget_used_pct: number | null;
    annualized_vol_pct: number | null;
    vol_budget_pct: number;
    var_95_yuan: number | null;
    var_95_pct: number | null;
    cvar_95_yuan: number | null;
    cvar_95_pct: number | null;
    var_99_yuan: number | null;
    var_99_pct: number | null;
    portfolio_beta: number | null;
    effective_n: number | null;
    weighted_dtl_days: number | null;
    override_count_90d: number;
    override_cost_90d_yuan: number;
    insufficient_history: boolean;
    missing_reason: string | null;
  };
  market_regime: {
    state: string | null;
    since: string | null;
    streak_days: number | null;
    sentiment_pctile: number | null;
    available: boolean;
  };
  breaches: Array<{
    id: string;
    rule_key: string;
    rule_label: string;
    severity: RiskSeverity;
    symbol: string | null;
    name: string | null;
    detail: string;
    suggestion: string;
    trigger_price: number | null;
    resolved_action: string | null;
  }>;
  underwater_series: Array<{
    trade_date: string;
    nav_index: number;
    drawdown_pct: number;
  }>;
  positions: Array<{
    symbol: string;
    name: string;
    exchange: string | null;
    sw_l1: string | null;
    shares: number;
    cost_price: number;
    latest_price: number | null;
    market_value: number;
    pnl_yuan: number | null;
    pnl_pct: number | null;
    weight_pct: number;
    cap_pct: number;
    atr_20: number | null;
    atr_pct: number | null;
    ma20: number | null;
    fixed_stop_pct: number;
    atr_multiplier: number;
    fixed_stop_price: number | null;
    atr_stop_price: number | null;
    tech_stop_price: number | null;
    custom_stop_price: number | null;
    effective_stop_price: number | null;
    stop_source: string | null;
    stop_buffer_pct: number | null;
    max_stop_loss_yuan: number | null;
    mcr_pct: number | null;
    beta: number | null;
    dtl_days: number | null;
    sample_days: number;
    red_flags: Array<{
      level: "crit" | "warn" | "safe";
      code: string;
      label: string;
    }>;
  }>;
  sector_exposures: Array<{
    sector: string;
    weight_pct: number;
    cap_pct: number;
    breached: boolean;
    symbols: string[];
  }>;
  correlation: {
    symbols: string[];
    names: string[];
    matrix: Array<Array<number | null>>;
    high_corr_pairs: Array<{
      a: string;
      a_name: string;
      b: string;
      b_name: string;
      corr: number;
    }>;
    window_days: number;
  };
  unavailable_notes: string[];
}

export type RiskDashboardPosition = RiskDashboardOut["positions"][number];
export type RiskBreachItem = RiskDashboardOut["breaches"][number];

export interface WhatIfCheck {
  key: string;
  label: string;
  status: "pass" | "warn" | "block";
  detail: string;
}

export interface WhatIfOut {
  symbol: string;
  name: string | null;
  latest_price: number | null;
  planned_amount_yuan: number;
  planned_shares: number | null;
  atr_20: number | null;
  atr_stop_price: number | null;
  atr_suggested_amount_yuan: number | null;
  atr_suggested_shares: number | null;
  risk_per_share: number | null;
  planned_risk_yuan: number | null;
  risk_budget_yuan: number | null;
  pre_weight_pct: number | null;
  post_weight_pct: number | null;
  single_cap_pct: number | null;
  sector: string | null;
  pre_sector_pct: number | null;
  post_sector_pct: number | null;
  sector_cap_pct: number | null;
  pre_var_95_yuan: number | null;
  post_var_95_yuan: number | null;
  var_delta_yuan: number | null;
  max_corr_symbol: string | null;
  max_corr_name: string | null;
  max_corr_value: number | null;
  verdict: "pass" | "warn" | "block";
  checks: WhatIfCheck[];
  missing_reason?: string | null;
}

export interface StressScenarioOut {
  key: string;
  name: string;
  description: string;
  index_shock_pct: number;
  estimated_pnl_yuan: number | null;
  estimated_pnl_pct: number | null;
  post_nav: number | null;
  post_drawdown_pct: number | null;
  post_tier: GlidepathTierLevel | null;
  post_tier_label: string | null;
  top_impacts: Array<{
    symbol: string;
    name: string;
    beta: number | null;
    shock_pct: number | null;
    pnl_yuan: number | null;
  }>;
}

export interface StressTestOut {
  as_of: string | null;
  source: string;
  total_nav: number;
  scenarios: StressScenarioOut[];
  unavailable_notes: string[];
}

export interface SystemicRiskOut {
  as_of: string | null;
  market_regime: {
    state: string | null;
    label: string | null;
    since: string | null;
    streak_days: number | null;
    available: boolean;
  };
  sentiment: {
    percentile: number | null;
    state: string | null;
    available: boolean;
  };
  liquidity: {
    turnover_yi: number | null;
    turnover_pctile: number | null;
    limit_down_count: number | null;
    limit_up_count: number | null;
    broken_rate: number | null;
    available: boolean;
  };
  black_swan_events: Array<{
    id: string;
    date: string;
    severity: "crit" | "warn" | "info";
    title: string;
    symbol: string | null;
    name: string | null;
    detail: string;
    category: string;
  }>;
  recommended_playbook_key: "normal" | "retreat" | "crisis";
  playbooks: Array<{
    key: "normal" | "retreat" | "crisis";
    title: string;
    subtitle: string;
    trigger_desc: string;
    max_position_pct: number;
    checklist: Array<{
      id: string;
      label: string;
      action: string;
      priority: "high" | "medium" | "low";
    }>;
  }>;
}

export interface RiskRuleConfigOut {
  id?: string;
  max_single_position_pct: number;
  max_sector_pct: number;
  dd_warn_pct: number;
  dd_defense_pct: number;
  dd_halt_pct: number;
  default_fixed_stop_pct: number;
  default_atr_multiplier: number;
  corr_warn_threshold: number;
  min_dtl_days_warn: number;
  vol_budget_pct: number;
  enforce_hard_block: boolean;
  enable_unlock_alert: boolean;
  enable_regulatory_alert: boolean;
  updated_at?: string | null;
}

export type RiskRuleConfigUpdateIn = Partial<Omit<RiskRuleConfigOut, "id" | "updated_at">>;

export interface RiskAuditLogOut {
  id: string;
  created_at: string;
  rule_key: string;
  rule_label: string;
  symbol: string | null;
  name: string | null;
  action: "execute" | "override";
  reason: string | null;
  trigger_price: number | null;
  price_5d: number | null;
  price_10d: number | null;
  impact_5d_yuan: number | null;
  impact_10d_yuan: number | null;
  override_cost_yuan: number | null;
}

export interface RiskAuditSummaryOut {
  window_days: number;
  override_count_90d: number;
  executed_count_90d: number;
  override_cost_90d_yuan: number;
  logs: RiskAuditLogOut[];
}

export interface RiskAuditCreateIn {
  rule_key: string;
  rule_label: string;
  symbol?: string | null;
  action: "execute" | "override";
  reason?: string | null;
  trigger_price?: number | null;
}

export function fetchRiskPortfolio() {
  return request<RiskPortfolioOut>("/api/v1/risk/portfolio");
}

export function updateRiskPortfolio(body: { name?: string; cash?: number; peak_nav?: number | null }) {
  return request<RiskPortfolioOut>("/api/v1/risk/portfolio", {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export function upsertRiskPosition(body: RiskPositionUpsertIn) {
  return request<RiskPositionRecord>("/api/v1/risk/positions", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function patchRiskPosition(symbol: string, body: RiskPositionPatchIn) {
  return request<RiskPositionRecord>(`/api/v1/risk/positions/${encodeURIComponent(symbol)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function deleteRiskPosition(symbol: string) {
  return request<void>(`/api/v1/risk/positions/${encodeURIComponent(symbol)}`, {
    method: "DELETE",
  });
}

export function importRiskPositions(body: {
  positions?: RiskPositionUpsertIn[];
  replace?: boolean;
  cash?: number;
  from_watchlist?: boolean;
}) {
  return request<RiskPortfolioOut>("/api/v1/risk/positions/import", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchRiskDashboard(params: { source: RiskDataSource; window?: number }) {
  return request<RiskDashboardOut>("/api/v1/risk/dashboard", {}, { params });
}

export function runWhatIf(body: {
  source: RiskDataSource;
  symbol: string;
  planned_amount_yuan: number;
  risk_budget_pct?: number;
  atr_multiplier?: number;
}) {
  return request<WhatIfOut>("/api/v1/risk/what-if", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchStressTests(source: RiskDataSource) {
  return request<StressTestOut>("/api/v1/risk/stress-test", {}, { params: { source } });
}

export function runCustomStressTest(body: { source: RiskDataSource; index_shock_pct: number }) {
  return request<StressScenarioOut>("/api/v1/risk/stress-test", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fetchSystemicRisk() {
  return request<SystemicRiskOut>("/api/v1/risk/systemic");
}

export function fetchRiskRules() {
  return request<RiskRuleConfigOut>("/api/v1/risk/rules");
}

export function updateRiskRules(body: RiskRuleConfigUpdateIn) {
  return request<RiskRuleConfigOut>("/api/v1/risk/rules", {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export function fetchRiskAudit(limit = 50) {
  return request<RiskAuditSummaryOut>("/api/v1/risk/audit", {}, { params: { limit } });
}

export function createRiskAudit(body: RiskAuditCreateIn) {
  return request<RiskAuditLogOut>("/api/v1/risk/audit", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function fmtRiskYuan(val: number | null | undefined): string {
  if (val == null || Number.isNaN(val)) return "—";
  const abs = Math.abs(val);
  const sign = val > 0 ? "+" : val < 0 ? "-" : "";
  if (abs >= 1e8) return `${sign}¥${(abs / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}¥${(abs / 1e4).toFixed(2)}万`;
  return `${sign}¥${abs.toFixed(0)}`;
}

export function fmtRiskPlainYuan(val: number | null | undefined): string {
  if (val == null || Number.isNaN(val)) return "—";
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1e8) return `${sign}¥${(abs / 1e8).toFixed(2)}亿`;
  if (abs >= 1e4) return `${sign}¥${(abs / 1e4).toFixed(2)}万`;
  return `${sign}¥${abs.toFixed(0)}`;
}

export function fmtRiskPct(val: number | null | undefined, signed = false, digits = 2): string {
  if (val == null || Number.isNaN(val)) return "—";
  const sign = signed && val > 0 ? "+" : "";
  return `${sign}${val.toFixed(digits)}%`;
}

export function fmtRiskPrice(val: number | null | undefined): string {
  if (val == null || Number.isNaN(val)) return "—";
  return `¥${val.toFixed(2)}`;
}

