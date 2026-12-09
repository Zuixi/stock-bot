import { apiDelete, apiGet, apiPatch, apiPost } from "./client";

export type WeightingMode = "confidence" | "inverse_vol" | "equal" | "industry_cap";
export type SignalAction = "buy" | "add" | "hold" | "trim" | "exit";
export type ConfidenceGrade = "A" | "B" | "C";

export interface UniverseRules {
  exclude_st: boolean;
  exclude_new_days: number;
  exclude_unlock_days: number;
  exclude_regulatory: boolean;
  exclude_company_red_flags?: boolean;
  exclude_bse: boolean;
  min_avg_amount_yi: number;
  sw_l1_allow: string[];
}

export interface FactorRules {
  max_pe_ttm: number | null;
  min_roe: number | null;
  min_ocf_to_net_profit?: number | null;
  max_pb: number | null;
  min_dv_ratio: number | null;
  min_trend_r2: number | null;
  require_ma_bullish: boolean;
  weight_quality: number;
  weight_value: number;
  weight_trend: number;
  weight_liquidity: number;
}

export interface RegimeOverlayRules {
  cold_max_pos: number;
  warming_max_pos: number;
  neutral_max_pos: number;
  hot_max_pos: number;
  cooling_max_pos: number;
  stop_loss_pct: number;
  max_single_weight: number;
  max_industry_weight: number;
  max_holdings: number;
  weighting_mode: WeightingMode;
}

export interface StrategyConfig {
  universe: UniverseRules;
  factors: FactorRules;
  regime: RegimeOverlayRules;
}

export interface StrategyItem {
  id: string;
  name: string;
  description: string;
  style_tag: string;
  is_template: boolean;
  base_template_key: string;
  config: StrategyConfig;
  updated_at: string | null;
}

export interface StrategyListResponse {
  items: StrategyItem[];
}

export interface StrategyCreatePayload {
  name: string;
  description?: string;
  base_template_key?: string;
  config: StrategyConfig;
}

export interface StrategyUpdatePayload {
  name?: string;
  description?: string;
  config?: StrategyConfig;
}

export interface FunnelStage {
  key: string;
  label: string;
  count: number;
  ratio_pct: number;
  hint: string;
}

export interface DimensionScore {
  key: string;
  label: string;
  score: number;
}

export interface StrategyHoldingSignal {
  symbol: string;
  ts_code: string;
  name: string;
  exchange: string;
  sw_l1: string | null;
  action: SignalAction;
  confidence: ConfidenceGrade;
  target_weight_pct: number;
  score: number;
  close: number | null;
  change_pct: number | null;
  pe_ttm: number | null;
  pb: number | null;
  roe: number | null;
  ocf_to_net_profit?: number | null;
  dv_ratio: number | null;
  trend_r2: number | null;
  annual_volatility: number | null;
  reason: string;
  invalidation: string;
  dimensions: DimensionScore[];
  basis: string[];
}

export interface IndustryExposure {
  sw_l1: string;
  weight_pct: number;
  benchmark_pct: number;
  active_pct: number;
  count: number;
}

export interface CorrelationPair {
  symbol_a: string;
  name_a: string;
  symbol_b: string;
  name_b: string;
  corr: number;
  warning: boolean;
}

export interface RegimeSnapshot {
  state: string;
  available: boolean;
  duration_days: number | null;
  sentiment_pct: number | null;
  recommended_max_pos_pct: number;
  allocated_pos_pct: number;
  as_of: string | null;
}

export interface StrategyEvaluateResponse {
  as_of: string | null;
  data_available: boolean;
  missing_reason: string | null;
  regime: RegimeSnapshot;
  funnel: FunnelStage[];
  signals: StrategyHoldingSignal[];
  industry_exposure: IndustryExposure[];
  correlation_pairs: CorrelationPair[];
  portfolio_vol_est_pct: number | null;
  concentration_hhi: number | null;
  cash_buffer_pct: number;
  watchlist_compared_count?: number;
  exit_warning_count?: number;
}

export interface StrategyBacktestPayload {
  config: StrategyConfig;
  benchmark?: string;
  lookback_years?: number;
  oos_ratio?: number;
  rebalance_days?: number;
}

export interface BacktestMetricPair {
  oos: number | null;
  is_val: number | null;
  benchmark: number | null;
}

export interface EquityPoint {
  date: string;
  strategy_nav: number;
  benchmark_nav: number;
  drawdown_pct: number;
  is_oos: boolean;
  regime_state: string | null;
}

export interface MonthlyReturnRow {
  year: number;
  is_oos_year: boolean;
  months: Array<number | null>;
  annual_pct: number | null;
}

export interface PlateauCell {
  roe_min: number;
  pe_max: number;
  sharpe_oos: number | null;
  is_current: boolean;
}

export interface AuditItem {
  key: string;
  title: string;
  passed: boolean;
  detail: string;
}

export interface StrategyBacktestResponse {
  as_of: string | null;
  benchmark: string;
  window_from: string | null;
  window_to: string | null;
  oos_from: string | null;
  sample_count: number;
  insufficient_sample: boolean;
  missing_reason: string | null;
  cagr_pct: BacktestMetricPair;
  alpha_pct: BacktestMetricPair;
  sharpe: BacktestMetricPair;
  max_drawdown_pct: BacktestMetricPair;
  win_rate_pct: BacktestMetricPair;
  turnover_annual: number | null;
  equity_curve: EquityPoint[];
  monthly_returns: MonthlyReturnRow[];
  plateau: PlateauCell[];
  audit: AuditItem[];
  cost_note: string;
}

export const fetchStrategies = (): Promise<StrategyListResponse> =>
  apiGet<StrategyListResponse>("/api/v1/strategies", undefined, { skipAuth: true });

export const createStrategy = (payload: StrategyCreatePayload): Promise<StrategyItem> =>
  apiPost<StrategyItem>("/api/v1/strategies", payload);

export const updateStrategy = (id: string, payload: StrategyUpdatePayload): Promise<StrategyItem> =>
  apiPatch<StrategyItem>(`/api/v1/strategies/${encodeURIComponent(id)}`, payload);

export const deleteStrategy = (id: string): Promise<{ deleted: boolean; id: string }> =>
  apiDelete<{ deleted: boolean; id: string }>(`/api/v1/strategies/${encodeURIComponent(id)}`);

export const evaluateStrategy = (
  config: StrategyConfig,
  opts?: { strategy_id?: string; benchmark?: string; compare_watchlist?: boolean }
): Promise<StrategyEvaluateResponse> =>
  apiPost<StrategyEvaluateResponse>(
    "/api/v1/strategies/evaluate",
    { config, ...opts },
    { skipAuth: true }
  );

export const runStrategyBacktest = (
  payload: StrategyBacktestPayload
): Promise<StrategyBacktestResponse> =>
  apiPost<StrategyBacktestResponse>("/api/v1/strategies/backtest", payload, {
    skipAuth: true,
  });
