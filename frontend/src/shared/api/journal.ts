import { apiGet, apiPost } from "./client";

/** 决策日志（S9，append-only）：`/api/v1/journal` */

export type JournalStatus = "open" | "due" | "reviewed";
export type JournalVerdict = "thesis_wrong" | "timing_wrong" | "discipline_break" | "right_for_wrong_reason" | "luck";
export type JournalInvalidationKind = "price_below" | "price_above" | "date_only";
export type JournalKind = "watch" | "buy" | "sell" | "pass" | "hold";
export type JournalPositionSize = "none" | "light" | "normal" | "heavy";
export type JournalBetType = "direction" | "relative" | "market";
export type JournalHorizon = 7 | 30 | 90;
export type JournalShareCIKey = "discipline_break" | "win";

export interface JournalInvalidation { kind: JournalInvalidationKind; value: number | string; }
export interface JournalSnapshotEvent { detector: string; headline: string; }
export interface JournalSectorFlowState { code: string; name: string; pct: number; rank?: number | null; }
export interface JournalBenchSpec { bet_type?: JournalBetType | null; kind?: string | null; industry_code?: string | null; industry_name?: string | null; fallback?: boolean | null; }
export interface JournalListResponse { items: JournalEntry[]; }
export interface JournalReviewPayload { verdict: JournalVerdict; note?: string; }
export interface JournalShareCI { n: number; successes: number; ci_low: number; ci_high: number; }
export interface JournalCalibrationBin { confidence: number; p?: number | null; n: number; hit_rate?: number | null; sufficient?: boolean | null; }
export interface JournalCalibration { n: number; bins?: JournalCalibrationBin[] | null; brier?: number | null; }
export interface JournalKindMedian { count?: number | null; median_net_excess_pct?: number | null; }
export interface JournalConsistency { n: number; consistent: number; share?: number | null; ci_low?: number | null; ci_high?: number | null; note?: string | null; }
export interface JournalSummary { open: number; due: number; reviewed: number; }

export interface JournalPeerHistorySelf {
  n: number; right: number; wrong: number;
  wrong_by?: Record<string, number> | null;
  right_for_wrong_reason?: number | null;
  luck?: number | null;
  insufficient?: boolean | null;
}

export interface JournalPeerHistoryMarket {
  as_of: string; n: number; t20_n?: number | null;
  t5_excess_med: number | null; t20_excess_med: number | null;
  min_sample?: number | null; insufficient?: boolean | null;
}

export interface JournalPeerHistory {
  version: string; computed_at: string;
  bucket: { sentiment: string; sector: string; ma20: string } | null;
  self: { same_symbol?: JournalPeerHistorySelf | null; same_bucket?: JournalPeerHistorySelf | null; min_sample?: number | null } | null;
  market: JournalPeerHistoryMarket | null;
  notes: string[];
}

export interface JournalSnapshot {
  price?: number | null; pct_chg?: number | null; ma20_dist_pct?: number | null;
  sentiment_percentile?: number | null; valuation_pct?: number | null;
  sector_flow_state?: JournalSectorFlowState | null;
  events?: JournalSnapshotEvent[] | null;
  missing_reason?: Record<string, string> | string | null;
  bench_spec?: JournalBenchSpec | null;
  bench_basis_note?: string | null;
}

export interface JournalEvaluation {
  outcome_pct: number | null; bench_pct: number | null; excess_pct: number | null; invalidation_hit: boolean | null;
  net_outcome_pct?: number | null; net_excess_pct?: number | null;
  bench_basis_note?: string | null; bench_fallback?: boolean | null;
  mae_pct?: number | null; first_touch_invalidation?: string | null;
  touched_then_reversed?: boolean | null; days_to_invalidation?: number | null; invalidation_observable?: boolean | null;
  earnings_in_window?: boolean | null; earnings_note?: string | null;
  unlock_in_window?: boolean | null; unlock_note?: string | null;
  missing_reason?: Record<string, string> | string | null;
}

export interface JournalReview extends JournalEvaluation {
  id?: number; entry_id?: number; reviewed_at?: string;
  verdict: JournalVerdict; note?: string | null;
}

export interface JournalEntry {
  id: number; symbol: string | null; kind: JournalKind; thesis: string;
  invalidation: JournalInvalidation; horizon_days: number;
  snapshot?: JournalSnapshot | null; created_at: string; due_on: string; status: JournalStatus;
  snapshot_summary?: string | null;
  evaluation?: JournalEvaluation | null; review?: JournalReview | null;
  bet_type?: JournalBetType | null; position_size?: JournalPositionSize | null;
  confidence?: number | null; reviewable?: boolean | null;
  peer_history?: JournalPeerHistory | null;
}

export interface JournalEntryCreate {
  symbol?: string; kind?: JournalKind; bet_type?: JournalBetType; position_size?: JournalPositionSize;
  confidence?: number; thesis: string; invalidation: JournalInvalidation; horizon_days: JournalHorizon;
}

export interface JournalStats {
  n: number; reviewed_n: number;
  by_verdict?: Partial<Record<JournalVerdict, number>> | null;
  by_attribution?: Partial<Record<JournalVerdict, number>> | null;
  avg_excess_pct: number | null; discipline_break_share: number | null;
  by_kind?: Partial<Record<JournalKind, number>> | null;
  avg_net_excess_pct?: number | null;
  share_ci?: Partial<Record<JournalShareCIKey, JournalShareCI>> | null;
  net_cost_bps?: number | null;
  multiple_comparison_note?: string | null; exclusion_note?: string | null;
  sample_sufficient?: boolean | null; min_reviewed_for_share?: number | null;
  by_size?: Partial<Record<JournalPositionSize, number>> | null;
  avg_weighted_excess_pct?: number | null;
  calibration?: JournalCalibration | null; calibration_note?: string | null;
  export_hint?: string | null;
  by_kind_median?: Partial<Record<JournalKind, JournalKindMedian>> | null;
  consistency?: JournalConsistency | null;
}

export const JOURNAL_EXPORT_FALLBACK = "/api/v1/journal/export?format=csv";

export function journalExportUrl(hint?: string | null): string {
  const trimmed = (hint ?? "").trim();
  return trimmed.length > 0 ? trimmed : JOURNAL_EXPORT_FALLBACK;
}

export const fetchJournalEntries = (status: JournalStatus): Promise<JournalListResponse> =>
  apiGet<JournalListResponse>("/api/v1/journal", { status });

export const createJournalEntry = (payload: JournalEntryCreate): Promise<JournalEntry> =>
  apiPost<JournalEntry>("/api/v1/journal", payload);

export const reviewJournalEntry = (id: number, payload: JournalReviewPayload): Promise<JournalReview> =>
  apiPost<JournalReview>(`/api/v1/journal/${id}/review`, payload);

export const fetchJournalStats = (): Promise<JournalStats> => apiGet<JournalStats>("/api/v1/journal/stats");

export const fetchJournalSummary = (): Promise<JournalSummary> =>
  apiGet<JournalSummary>("/api/v1/journal/summary", undefined, { skipAuth: true });

export function summaryCount(summary: JournalSummary | null | undefined, key: keyof JournalSummary): number | null {
  const value = summary?.[key];
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? Math.trunc(value) : null;
}
