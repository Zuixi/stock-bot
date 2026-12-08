import { apiGet } from "@/shared/api/client";

const COMPOSITE_PATH = "/api/v1/market/sentiment/composite";

interface BackendWithheldLeg { key?: string; weight?: number; late_arrival?: boolean; reason?: string | null }
interface BackendWithheld {
  as_of?: string; leg_count?: number; total_legs?: number; effective_weight?: number | null;
  min_effective_weight?: number; missing?: BackendWithheldLeg[] | null; missing_reason?: string | null;
}
interface BackendComposite {
  as_of?: string | null; value?: number | null; window?: number | null; sample_count?: number | null;
  percentile?: number | null; insufficient_history?: boolean | null; legs?: string[] | null;
  leg_count?: number | null; total_legs?: number | null; effective_weight?: number | null;
  min_effective_weight?: number | null; caliber_version?: string | null; expected_as_of?: string | null;
  lag_trading_days?: number | null; stale?: boolean | null; provisional?: boolean | null;
  latest_withheld?: BackendWithheld | null;
}

export interface SentimentCompositeWithheldLeg {
  key: string; weight: number; lateArrival: boolean; reason: string | null;
}
export interface SentimentCompositeWithheld {
  asOf: string; legCount: number; totalLegs: number; effectiveWeight: number | null;
  minEffectiveWeight: number; missing: SentimentCompositeWithheldLeg[] | null; missingReason: string | null;
}
export interface SentimentComposite {
  asOf: string | null; value: number | null; window: number | null; sampleCount: number | null;
  percentile: number | null; insufficientHistory: boolean; legs: string[]; legCount: number | null;
  totalLegs: number | null; effectiveWeight: number | null; minEffectiveWeight: number | null;
  caliberVersion: string | null; expectedAsOf: string | null; lagTradingDays: number | null;
  stale: boolean | null; provisional: boolean | null; latestWithheld: SentimentCompositeWithheld | null;
}

function mapWithheld(b?: BackendWithheld | null): SentimentCompositeWithheld | null {
  if (!b?.as_of) return null;
  const missing = Array.isArray(b.missing)
    ? b.missing.filter((m): m is BackendWithheldLeg => typeof m?.key === "string").map((m) => ({
        key: m.key as string,
        weight: typeof m.weight === "number" ? m.weight : 0,
        lateArrival: Boolean(m.late_arrival),
        reason: typeof m.reason === "string" ? m.reason : null,
      }))
    : null;
  return {
    asOf: b.as_of,
    legCount: typeof b.leg_count === "number" ? b.leg_count : 0,
    totalLegs: typeof b.total_legs === "number" ? b.total_legs : 0,
    effectiveWeight: b.effective_weight ?? null,
    minEffectiveWeight: typeof b.min_effective_weight === "number" ? b.min_effective_weight : 0.8,
    missing,
    missingReason: typeof b.missing_reason === "string" ? b.missing_reason : null,
  };
}

function mapComposite(b: BackendComposite): SentimentComposite {
  const legs = Array.isArray(b.legs) ? b.legs.filter((k): k is string => typeof k === "string") : [];
  return {
    asOf: b.as_of ?? null,
    value: b.value ?? null,
    window: b.window ?? null,
    sampleCount: b.sample_count ?? null,
    percentile: b.percentile ?? null,
    insufficientHistory: Boolean(b.insufficient_history),
    legs,
    legCount: b.leg_count ?? (legs.length > 0 ? legs.length : null),
    totalLegs: b.total_legs ?? null,
    effectiveWeight: b.effective_weight ?? null,
    minEffectiveWeight: b.min_effective_weight ?? null,
    caliberVersion: b.caliber_version ?? null,
    expectedAsOf: b.expected_as_of ?? null,
    lagTradingDays: b.lag_trading_days ?? null,
    stale: b.stale ?? null,
    provisional: b.provisional ?? null,
    latestWithheld: mapWithheld(b.latest_withheld),
  };
}

export function fetchSentimentComposite(): Promise<SentimentComposite> {
  return apiGet<BackendComposite>(COMPOSITE_PATH).then(mapComposite);
}
