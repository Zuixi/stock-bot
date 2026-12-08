import type {
  JournalCalibration,
  JournalCalibrationBin,
  JournalConsistency,
  JournalEvaluation,
  JournalShareCI,
} from "@/shared/api/journal";

export const COST_ROUND_TRIP_BPS = 12;
export const MIN_SHARE_SAMPLE = 5;
export const MIN_CALIBRATION_BIN_SAMPLE = 10;
export const MIN_CALIBRATION_SAMPLE = 20;
export const GROSS_FALLBACK_LABEL = "净字段缺失，显示毛口径";

export type MetricBasis = "net" | "gross" | "none";
export interface BasisValue {
  value: number | null | undefined;
  basis: MetricBasis;
}

const isNum = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);

export const formatSignedPct = (v: number | null | undefined) =>
  v == null || Number.isNaN(v) ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}%`;

export const formatShare = (v: number | null | undefined) =>
  v == null || Number.isNaN(v) ? "—" : `${(v * 100).toFixed(1)}%`;

export const netBasisLabel = (bps: number | null | undefined) =>
  `毛/净（成本 ${bps ?? COST_ROUND_TRIP_BPS}bp）`;

export function pickBasisValue(gross: number | null | undefined, net: number | null | undefined): BasisValue {
  if (net != null && !Number.isNaN(net)) return { value: net, basis: "net" };
  if (gross != null && !Number.isNaN(gross)) return { value: gross, basis: "gross" };
  return { value: null, basis: "none" };
}

export const netOutcomeOf = (e: JournalEvaluation | null | undefined) => pickBasisValue(e?.outcome_pct, e?.net_outcome_pct);
export const netExcessOf = (e: JournalEvaluation | null | undefined) => pickBasisValue(e?.excess_pct, e?.net_excess_pct);

export function formatShareWithCi(ci: JournalShareCI | null | undefined): string | null {
  if (!ci || !Number.isFinite(ci.n) || ci.n < MIN_SHARE_SAMPLE) return null;
  return `${ci.successes}/${ci.n}（95% 区间 ${Math.round(ci.ci_low * 100)}%–${Math.round(ci.ci_high * 100)}%）`;
}

export const formatShareOrSample = (ci: JournalShareCI | null | undefined, fallback: number | null | undefined) =>
  ci ? (formatShareWithCi(ci) ?? "样本不足") : formatShare(fallback);

export function hasCalibrationCurve(c: JournalCalibration | null | undefined): c is JournalCalibration {
  return !!c && Number.isFinite(c.n) && c.n >= MIN_CALIBRATION_SAMPLE;
}

export function formatCalibrationRate(bin: JournalCalibrationBin): string {
  const n = Number.isFinite(bin.n) ? bin.n : 0;
  return n < MIN_CALIBRATION_BIN_SAMPLE || bin.sufficient === false ? `样本不足（n=${n}）` : formatShare(bin.hit_rate);
}

export const formatBrier = (brier: number | null | undefined) =>
  brier == null || Number.isNaN(brier) ? null : brier.toFixed(3);

export function formatConsistency(c: JournalConsistency | null | undefined): string | null {
  if (!c || !Number.isFinite(c.n)) return null;
  if (c.n < MIN_SHARE_SAMPLE) return "样本不足";
  const ok = Number.isFinite(c.consistent) ? c.consistent : 0;
  if (!isNum(c.ci_low) || !isNum(c.ci_high)) return `${ok}/${c.n}`;
  return `${ok}/${c.n}（95% 区间 ${Math.round(c.ci_low * 100)}%–${Math.round(c.ci_high * 100)}%）`;
}

export const RESULT_CRITICAL_MISSING_KEYS: readonly string[] = [
  "outcome_pct",
  "bench_pct",
  "excess_pct",
  "invalidation_hit",
  "net_outcome_pct",
  "net_excess_pct",
];

export function hasUnreadyMissingReason(reason: JournalEvaluation["missing_reason"] | null | undefined): boolean {
  if (reason == null) return false;
  if (typeof reason === "string") return reason.trim().length > 0;
  return RESULT_CRITICAL_MISSING_KEYS.some((k) => {
    const v = (reason as Record<string, string>)[k];
    return v != null && String(v).trim().length > 0;
  });
}

export function isEvaluationReady(e: JournalEvaluation | null | undefined): boolean {
  if (!e) return false;
  if (!isNum(e.outcome_pct) || !isNum(e.bench_pct) || typeof e.invalidation_hit !== "boolean") return false;
  return !hasUnreadyMissingReason(e.missing_reason);
}
