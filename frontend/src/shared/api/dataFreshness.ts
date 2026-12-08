import { apiGet } from "./client";

export interface CoverageDomain {
  domain: string;
  table: string;
  date_column: string;
  row_count: number;
  have_days: number;
  complete_days: number;
  trading_days: number;
  cover_pct: number | null;
  missing_days: string[];
  extra_days: string[];
  first_day: string | null;
  last_day: string | null;
  status: string;
  degraded_trading_calendar: boolean;
}

export interface RefreshableDomain {
  latest_in_db: string | null;
  missing_days: string[];
  partial_days: string[];
  refetched: string[];
  status: string;
}

export interface FailedJob {
  job_id: string;
  error: string;
  at: string;
}

export interface DataFreshness {
  as_of: string;
  expected_latest: string | null;
  expected_days: number;
  universe: number;
  quotes_symbols_latest: number | null;
  degraded_calendar: boolean;
  apply: boolean;
  domains: Record<string, RefreshableDomain>;
  coverage: CoverageDomain[];
  failed_jobs: FailedJob[];
}

export const fetchDataFreshness = (): Promise<DataFreshness> =>
  apiGet<DataFreshness>("/api/v1/market/data-freshness");
