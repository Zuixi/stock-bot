import { apiGet, apiPost } from "./client";
import type { Exchange, SwChainNode } from "@/shared/types";

export type RedFlagLevel = "high" | "medium" | "pass";
export type StatementBasis = "q" | "ttm" | "fy" | "ytd";

export interface RedFlagItem {
  key: string;
  group: "财务法务" | "交易治理";
  level: RedFlagLevel;
  title: string;
  value_text: string;
  threshold_text: string;
  detail: string;
  source: string;
}

export interface EnterpriseValueInfo {
  market_cap_yi: number | null;
  cash_yi: number | null;
  short_debt_yi: number | null;
  long_debt_yi: number | null;
  interest_debt_yi: number | null;
  minority_interest_yi: number | null;
  net_debt_yi: number | null;
  ev_yi: number | null;
  ev_to_ebitda: number | null;
  cash_to_short_debt: number | null;
  interest_debt_ratio: number | null;
  free_float_pct: number | null;
  total_share_yi: number | null;
  float_share_yi: number | null;
  free_share_yi: number | null;
  dv_ratio: number | null;
  buyback_12m_yi: number | null;
  buyback_yield_pct: number | null;
  total_shareholder_yield_pct: number | null;
}

export interface DupontPoint {
  period: string;
  roe: number | null;
  net_margin: number | null;
  asset_turnover: number | null;
  equity_multiplier: number | null;
}

export interface EarningsQualityInfo {
  period: string | null;
  ocf_to_net_profit: number | null;
  cash_to_revenue: number | null;
  deduct_to_net_profit: number | null;
  ocf_yi: number | null;
  approx_fcf_yi: number | null;
  n_income_attr_p_yi: number | null;
  deduct_n_income_yi: number | null;
}

export interface BusinessProfileInfo {
  period: string | null;
  fix_asset_ratio: number | null;
  intan_asset_ratio: number | null;
  ar_to_revenue: number | null;
  inv_to_revenue: number | null;
  rd_to_revenue: number | null;
  capex_to_ocf: number | null;
}

export interface PeerMetricItem {
  symbol: string;
  exchange: Exchange;
  name: string;
  is_self: boolean;
  latest_price: number | null;
  change_percent: number | null;
  market_cap_yi: number | null;
  ev_yi: number | null;
  pe_ttm: number | null;
  pb: number | null;
  ps_ttm: number | null;
  roe: number | null;
  gross_margin: number | null;
  net_margin: number | null;
  revenue_yoy: number | null;
  profit_yoy: number | null;
  ocf_to_net_profit: number | null;
}

export interface PeerBenchmarksInfo {
  industry_code: string | null;
  industry_name: string | null;
  peer_count: number;
  median_pe_ttm: number | null;
  median_pb: number | null;
  median_roe: number | null;
  median_gross_margin: number | null;
  median_net_margin: number | null;
  median_revenue_yoy: number | null;
  median_profit_yoy: number | null;
  pe_premium_pct: number | null;
  pb_premium_pct: number | null;
  peers: PeerMetricItem[];
}

export interface IndustryKpiItem {
  industry_key: string;
  metric_key: string;
  label: string;
  value: number | null;
  unit: string | null;
  period: string | null;
  source: string | null;
  source_tier: string | null;
}

export interface MarginHistoryPoint {
  period: string;
  self_gross_margin: number | null;
  peer_median_gross_margin: number | null;
}

export interface UpcomingFloatItem {
  float_date: string;
  float_share: number | null;
  float_ratio: number | null;
  holder_name: string | null;
  share_type: string | null;
}

export interface MainBusinessItem {
  bz_item: string;
  bz_sales_yi: number | null;
  bz_profit_yi: number | null;
  bz_cost_yi: number | null;
  revenue_share_pct: number | null;
  gross_margin_pct: number | null;
}

export interface ExecutiveItem {
  name: string;
  title: string;
  lev: string | null;
  gender: string | null;
  edu: string | null;
  begin_date: string | null;
  end_date: string | null;
  reward_wan: number | null;
  hold_vol_wan: number | null;
}

export interface DividendItem {
  end_date: string;
  ann_date: string | null;
  div_proc: string;
  cash_div_tax: number | null;
  cash_div: number | null;
  stk_div: number | null;
  ex_date: string | null;
  pay_date: string | null;
}

export interface TopHolderItem {
  holder_name: string;
  holder_type: string | null;
  hold_amount_wan: number | null;
  hold_ratio: number | null;
  hold_float_ratio: number | null;
  hold_change_wan: number | null;
}

export interface HolderNumberPoint {
  end_date: string;
  holder_num: number;
}

export interface HolderTradeItem {
  ann_date: string;
  holder_name: string;
  holder_type: string | null;
  in_de: string;
  change_vol_wan: number | null;
  change_ratio: number | null;
  after_ratio: number | null;
  avg_price: number | null;
}

export interface PledgeStatItem {
  end_date: string;
  pledge_count: number | null;
  unrest_pledge_wan: number | null;
  rest_pledge_wan: number | null;
  total_share_wan: number | null;
  pledge_ratio: number | null;
}

export interface AuditOpinionItem {
  end_date: string;
  ann_date: string | null;
  audit_result: string;
  audit_fees_wan: number | null;
  audit_agency: string | null;
  audit_sign: string | null;
}

export interface EarningsEventItem {
  event_kind: string;
  end_date: string;
  ann_date: string;
  event_type: string | null;
  p_change_min: number | null;
  p_change_max: number | null;
  net_profit_min_yi: number | null;
  net_profit_max_yi: number | null;
  revenue_yi: number | null;
  eps: number | null;
  summary: string | null;
}

export interface CompanyDossier {
  synced_at: string | null;
  status: string | null;
  goodwill_yi: number | null;
  goodwill_period: string | null;
  main_business_period: string | null;
  main_business_products: MainBusinessItem[];
  main_business_regions: MainBusinessItem[];
  executives: ExecutiveItem[];
  dividends: DividendItem[];
  holder_trades: HolderTradeItem[];
  top10_period: string | null;
  top10_holders: TopHolderItem[];
  top10_floatholders: TopHolderItem[];
  holder_numbers: HolderNumberPoint[];
  pledge_latest: PledgeStatItem | null;
  pledge_history: PledgeStatItem[];
  audits: AuditOpinionItem[];
  earnings_events: EarningsEventItem[];
}

export interface CompanyAnalysis {
  exchange: Exchange;
  symbol: string;
  name: string;
  as_of: string | null;
  latest_period: string | null;
  eps_ttm: number | null;
  sw_chain: SwChainNode[];
  enterprise_value: EnterpriseValueInfo;
  red_flags: RedFlagItem[];
  red_flag_high_count: number;
  red_flag_medium_count: number;
  dupont: DupontPoint[];
  earnings_quality: EarningsQualityInfo;
  business_profile: BusinessProfileInfo;
  peers: PeerBenchmarksInfo;
  industry_workbench_key: string | null;
  industry_workbench_name?: string | null;
  industry_kpis: IndustryKpiItem[];
  gm_history: MarginHistoryPoint[];
  upcoming_floats: UpcomingFloatItem[];
  upcoming_floats_90d_ratio: number | null;
  block_trade_90d_count: number;
  block_trade_90d_amount_yi: number | null;
  block_trade_90d_discount_pct: number | null;
  repurchase_5y_yi: number | null;
  revision_periods: string[];
  dossier?: CompanyDossier;
}

export interface StatementPeriodCol {
  period: string;
  label: string;
  report_type: string | null;
  ann_date: string | null;
  revision_count: number;
}

export interface StatementRow {
  key: string;
  label: string;
  is_money: boolean;
  is_bold: boolean;
  is_common_base: boolean;
  values: Array<number | null>;
}

export interface CompanyStatementsMatrix {
  exchange: Exchange;
  symbol: string;
  name: string;
  basis: StatementBasis;
  periods: StatementPeriodCol[];
  income: StatementRow[];
  balance: StatementRow[];
  cashflow: StatementRow[];
}

export interface CompanyScreenerItem {
  exchange: Exchange;
  symbol: string;
  name: string;
  sw_l1: string | null;
  sw_l2: string | null;
  sw_l3: string | null;
  latest_price: number | null;
  change_percent: number | null;
  market_cap_yi: number | null;
  pe_ttm: number | null;
  pb: number | null;
  dv_ratio: number | null;
  roe: number | null;
  revenue_yoy: number | null;
  profit_yoy: number | null;
  ocf_to_net_profit: number | null;
  debt_to_asset: number | null;
  red_flag_high_count: number;
  red_flag_medium_count: number;
  upcoming_float_90d_ratio: number | null;
  industry_workbench_key: string | null;
}

export interface CompanyScreenerResponse {
  items: CompanyScreenerItem[];
  total: number;
  page: number;
  page_size: number;
  sw_l1_options: string[];
  as_of: string | null;
}

export interface CompanyCompareResponse {
  items: PeerMetricItem[];
  as_of: string | null;
}

export interface ReportRevisionItem {
  id: number;
  end_date: string;
  report_type: string;
  ann_date: string | null;
  update_flag: string | null;
  quality_status: string;
  superseded_at: string;
}

export const fetchCompanyAnalysis = (symbol: string): Promise<CompanyAnalysis> =>
  apiGet<CompanyAnalysis>(`/api/v1/companies/${symbol}/analysis`);

export const syncCompanyDossier = (symbol: string): Promise<Record<string, unknown>> =>
  apiPost<Record<string, unknown>>(`/api/v1/companies/${symbol}/sync-dossier`);

export const fetchCompanyStatements = (
  symbol: string,
  basis: StatementBasis,
  periodCount = 8
): Promise<CompanyStatementsMatrix> =>
  apiGet<CompanyStatementsMatrix>(`/api/v1/companies/${symbol}/statements`, {
    basis,
    period_count: periodCount,
  });

export const fetchCompanyScreener = (params: {
  keyword?: string;
  sw_l1?: string;
  exclude_red_flags?: boolean;
  quality_only?: boolean;
  no_upcoming_unlock?: boolean;
  sort_by?: string;
  sort_order?: string;
  page?: number;
  page_size?: number;
}): Promise<CompanyScreenerResponse> =>
  apiGet<CompanyScreenerResponse>("/api/v1/companies/screener", params);

export const fetchCompanyCompare = (symbols: string[]): Promise<CompanyCompareResponse> =>
  apiGet<CompanyCompareResponse>("/api/v1/companies/compare", { symbols: symbols.join(",") });

export const fetchReportRevisions = (
  exchange: Exchange,
  symbol: string,
  endDate: string
): Promise<ReportRevisionItem[]> =>
  apiGet<ReportRevisionItem[]>(
    `/api/v1/exchanges/${exchange}/stocks/${symbol}/financial-reports/${endDate}/revisions`
  );
