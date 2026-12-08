import { apiGet } from "./client";

export type TriageSeverity = "risk" | "event" | "attention" | "background";
export type TriageState = "ok" | "no_data" | "no_watchlist";
export interface TriageFact { label: string; value: number | string; unit: string; }
export interface TriageRulesResponse { rules: TriageRule[]; }

export interface TriageItem {
  symbol: string; name: string; detector: string; severity: TriageSeverity;
  headline: string; facts: TriageFact[]; as_of: string; source: string; verify: string;
  rule_text: string; rule_version: string; source_table: string;
}

export interface TriageRuleStats {
  as_of: string; window_months: number; signals: number; days: number; per_day: number;
  t1_excess_med: number | null; t5_excess_med: number | null; t20_excess_med: number | null;
  t5_p05: number | null; basis: string;
}

export interface TriageRule {
  key: string; label: string; severity: TriageSeverity; version: string;
  rule_text: string; definition: string; thresholds: Record<string, number>;
  source_tables: string[]; update_note: string; failure_modes: string[];
  stats: TriageRuleStats | null; stats_note: string | null;
}

export interface TriageResponse {
  as_of: string; state: TriageState; quiet_count: number; folded: number;
  items: TriageItem[]; unavailable: string[]; unavailable_keys?: string[]; disclaimer: string;
}

export const fetchTriage = (): Promise<TriageResponse> => apiGet<TriageResponse>("/api/v1/watchlists/triage");
export const fetchTriageRules = (): Promise<TriageRulesResponse> => apiGet<TriageRulesResponse>("/api/v1/watchlists/triage/rules");
export const fetchTriageBadge = (): Promise<TriageResponse> => apiGet<TriageResponse>("/api/v1/watchlists/triage", undefined, { skipAuth: true });

export function triageHitCount(data: TriageResponse | null | undefined): number | null {
  if (!data) return null;
  const items = Array.isArray(data.items) ? data.items.length : 0;
  const folded = typeof data.folded === "number" && Number.isFinite(data.folded) ? Math.max(0, Math.trunc(data.folded)) : 0;
  return items + folded;
}
