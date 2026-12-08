import { apiGet } from "./client";

export const REGIME_STATE_ORDER: readonly string[] = ["冰点", "修复", "亢奋", "退潮", "中性"];

export interface RegimeForwardBucket {
  n: number | null;
  median_pct: number | null;
  p05_pct: number | null;
}

export interface MarketRegime {
  state: string | null;
  since: string | null;
  duration_days: number | null;
  transition: Record<string, number>;
  forward: Record<string, RegimeForwardBucket | null>;
  notes: string[];
  as_of: string | null;
  version: string | null;
}

const numOrNull = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const strOrNull = (v: unknown): string | null => (typeof v === "string" && v.trim().length > 0 ? v : null);

export function normalizeRegime(raw: unknown): MarketRegime {
  const source = (raw ?? {}) as Record<string, unknown>;
  const transition: Record<string, number> = {};
  if (source.transition && typeof source.transition === "object") {
    for (const [to, val] of Object.entries(source.transition as Record<string, unknown>)) {
      const prob = numOrNull(val);
      if (prob !== null) transition[to] = prob;
    }
  }
  const forward: Record<string, RegimeForwardBucket | null> = {};
  if (source.forward && typeof source.forward === "object") {
    for (const [horizon, bucket] of Object.entries(source.forward as Record<string, unknown>)) {
      if (!bucket || typeof bucket !== "object") {
        forward[horizon] = null;
        continue;
      }
      const cell = bucket as Record<string, unknown>;
      forward[horizon] = {
        n: numOrNull(cell.n),
        median_pct: numOrNull(cell.median_pct),
        p05_pct: numOrNull(cell.p05_pct),
      };
    }
  }
  const notes = Array.isArray(source.notes)
    ? source.notes.filter((n): n is string => typeof n === "string" && n.trim().length > 0)
    : [];
  return {
    state: strOrNull(source.state),
    since: strOrNull(source.since),
    duration_days: numOrNull(source.duration_days),
    transition,
    forward,
    notes,
    as_of: strOrNull(source.as_of),
    version: strOrNull(source.version),
  };
}

export const fetchRegime = (): Promise<MarketRegime> =>
  apiGet<unknown>("/api/v1/market/regime", undefined, { skipAuth: true }).then(normalizeRegime);
