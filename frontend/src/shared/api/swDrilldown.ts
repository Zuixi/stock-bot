import { apiGet } from "./client";

export interface KlineMedian {
  open: number | null; high: number | null; low: number | null; close: number | null;
  quoted_count: number; up_count: number; down_count: number;
}

export interface Scd2Coverage {
  last_run_as_of: string | null; last_run_status: string | null; fully_ingested: boolean;
  index_codes: number; rows_inserted: number; rows_updated: number; zero_row_indices: number;
  detail: string | null;
}

export interface IndustryQuote {
  code: string; name: string; level: number; parent_code: string | null;
  member_count: number; quoted_count: number; up_count: number; down_count: number;
  member_source: "level" | "rollup"; member_source_note: string | null;
  kline_median: KlineMedian;
  pct_chg_weighted: number | null; pct_chg_covered: number;
  turnover_rate_weighted: number | null; turnover_rate_covered: number;
  volume: number | null; volume_covered: number;
  volume_ratio_weighted: number | null; volume_ratio_covered: number;
  amplitude: number | null; amplitude_covered: number;
  amount: number | null; amount_covered: number;
}

export interface IndustryLevelItem { code: string; name: string; level: number; stock_count: number; metrics: IndustryQuote | null; }

interface SwDrillBase {
  as_of: string | null; as_of_quality: "complete" | "partial" | "fallback"; as_of_reason: string | null;
  scd2_as_of: string | null; scd2_available: boolean; scd2_note: string | null; scd2_coverage: Scd2Coverage;
}

export interface IndustryLevelResponse extends SwDrillBase { level: number; parent: IndustryLevelItem | null; items: IndustryLevelItem[]; }
export interface IndustryMembersResponse extends SwDrillBase { chain: IndustryLevelItem[]; metrics: IndustryQuote | null; items: IndustryMember[]; }

export interface IndustryMember {
  symbol: string; stock_code: string; name: string | null;
  effective_from: string; effective_to: string | null; quoted: boolean;
  open: number | null; high: number | null; low: number | null; close: number | null;
  pct_chg: number | null; turnover_rate: number | null; volume: number | null;
  volume_ratio: number | null; amplitude: number | null; amount: number | null;
}

const drillParams = (asOf?: string) => (asOf ? { as_of: asOf } : undefined);

export const fetchIndustryLevel = (
  level: 1 | 2 | 3,
  opts: { level1Code?: string; level2Code?: string; asOf?: string } = {}
): Promise<IndustryLevelResponse> =>
  apiGet<IndustryLevelResponse>(`/api/v1/market/sw-industry/drill/levels/${level}`, {
    level1_code: opts.level1Code, level2_code: opts.level2Code, ...drillParams(opts.asOf),
  });

export const fetchIndustryMetrics = (opts: {
  level1Code: string; level2Code?: string; level3Code?: string; asOf?: string;
}): Promise<IndustryQuote> =>
  apiGet<IndustryQuote>("/api/v1/market/sw-industry/drill/metrics", {
    level1_code: opts.level1Code, level2_code: opts.level2Code, level3_code: opts.level3Code, ...drillParams(opts.asOf),
  });

export const fetchIndustryMembers = (opts: {
  level1Code: string; level2Code: string; level3Code: string; asOf?: string;
}): Promise<IndustryMembersResponse> =>
  apiGet<IndustryMembersResponse>("/api/v1/market/sw-industry/drill/members", {
    level1_code: opts.level1Code, level2_code: opts.level2Code, level3_code: opts.level3Code, ...drillParams(opts.asOf),
  });
