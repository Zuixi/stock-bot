import { apiGet } from "@/shared/api/client";

export type RankingBoardKey =
  | "market_cap" | "dividend_yield" | "monthly_gain" | "monthly_loss"
  | "half_year_profit" | "annual_profit" | "roe";
export type RankingBoardCategory = "valuation" | "price" | "financial";
export type RankingBoardSource = "daily_basic" | "daily_quotes_window" | "financial_statement";

export interface FinancialReportRef {
  endDate: string; reportType: string; annDate: string; annDateSource: "f_ann_date" | "ann_date";
}
export interface RankingBoardItem {
  rank: number; symbol: string; name: string; exchange?: string | null;
  close?: number | null; pct_chg?: number | null; total_mv?: number | null;
  dv_ratio?: number | null; monthly_pct_chg?: number | null;
  n_income_attr_p?: number | null; roe?: number | null;
  is_st: boolean; is_new_stock: boolean; financial_report?: FinancialReportRef | null;
}
export interface RankingCaliber { tradeDate: string; financialPeriod: string; sampleScope: string }
export interface RankingBoardEnvelope {
  asOf: string; asOfQuality: string; asOfReason: string | null; isLatestTradingDay: boolean;
  key: RankingBoardKey; label: string; category: RankingBoardCategory; source: RankingBoardSource;
  sortDirection: "DESC" | "ASC"; metricUnit: string; limit: number;
  returnedRows: number; eligibleRows: number; truncatedTies: boolean;
  notes: string[]; caliber: RankingCaliber; items: RankingBoardItem[];
}

interface BackendFinancialReportRef { end_date: string; report_type: string; ann_date: string; ann_date_source: "f_ann_date" | "ann_date" }
interface BackendRankingBoardResponse {
  as_of: string; as_of_quality?: string; as_of_reason?: string | null; is_latest_trading_day: boolean;
  key: RankingBoardKey; label: string; category: RankingBoardCategory; source: RankingBoardSource;
  sort_direction: "DESC" | "ASC"; metric_unit: string; limit: number;
  returned_rows: number; eligible_rows: number; truncated_ties: boolean; notes: string[];
  caliber: { trade_date: string; financial_period: string; sample_scope: string };
  items: Array<Omit<RankingBoardItem, "financial_report"> & { financial_report?: BackendFinancialReportRef | null }>;
}

export const RANKING_BOARD_TABS: ReadonlyArray<{ key: RankingBoardKey; label: string; category: RankingBoardCategory }> = [
  { key: "market_cap", label: "市值", category: "valuation" },
  { key: "dividend_yield", label: "股息率", category: "valuation" },
  { key: "monthly_gain", label: "月度涨幅", category: "price" },
  { key: "monthly_loss", label: "月度跌幅", category: "price" },
  { key: "half_year_profit", label: "半年利润", category: "financial" },
  { key: "annual_profit", label: "年利润", category: "financial" },
  { key: "roe", label: "ROE", category: "financial" },
];

export const RANKING_CATEGORY_LABEL: Record<RankingBoardCategory, string> = {
  valuation: "估值", price: "行情", financial: "财务",
};

export const isRankingBoardKey = (value: string | undefined): value is RankingBoardKey =>
  RANKING_BOARD_TABS.some((tab) => tab.key === value);

export const RANKING_BOARD_LIMIT = 100;

export function fetchRankingBoard(key: RankingBoardKey, limit = RANKING_BOARD_LIMIT): Promise<RankingBoardEnvelope> {
  return apiGet<BackendRankingBoardResponse>(`/api/v1/market/rankings/boards/${key}?limit=${limit}`).then((b) => ({
    asOf: b.as_of, asOfQuality: b.as_of_quality ?? "partial", asOfReason: b.as_of_reason ?? null,
    isLatestTradingDay: b.is_latest_trading_day, key: b.key, label: b.label, category: b.category,
    source: b.source, sortDirection: b.sort_direction, metricUnit: b.metric_unit, limit: b.limit,
    returnedRows: b.returned_rows, eligibleRows: b.eligible_rows, truncatedTies: b.truncated_ties,
    notes: b.notes ?? [],
    caliber: { tradeDate: b.caliber.trade_date, financialPeriod: b.caliber.financial_period, sampleScope: b.caliber.sample_scope },
    items: (b.items ?? []).map((item) => ({
      ...item, is_st: Boolean(item.is_st), is_new_stock: Boolean(item.is_new_stock),
      financial_report: item.financial_report ? {
        endDate: item.financial_report.end_date, reportType: item.financial_report.report_type,
        annDate: item.financial_report.ann_date, annDateSource: item.financial_report.ann_date_source,
      } : null,
    })),
  }));
}
