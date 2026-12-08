import type { SentimentMetricUnit } from "@/shared/api/limitUp";

export const metricUnitSuffix = (unit: SentimentMetricUnit): string =>
  unit === "count" ? "家" : unit === "board" ? "板" : "%";

export const metricAxisSuffix = metricUnitSuffix;
export const metricAxisValue = (value: number, unit: SentimentMetricUnit): number =>
  unit === "ratio" ? value * 100 : value;

function fmtScaled(value: number | null | undefined, unit: SentimentMetricUnit, digits: number): string {
  if (value == null || Number.isNaN(value)) return "--";
  if (unit === "ratio" || unit === "pct") return `${metricAxisValue(value, unit).toFixed(digits)}%`;
  return `${Math.round(value)}`;
}

export const formatMetricDisplay = (v: number | null | undefined, u: SentimentMetricUnit) => fmtScaled(v, u, 2);
export const formatMetricCompact = (v: number | null | undefined, u: SentimentMetricUnit) => fmtScaled(v, u, 1);

export function formatMetricDelta(delta: number | null | undefined, unit: SentimentMetricUnit): string {
  if (delta == null || Number.isNaN(delta)) return "--";
  const sign = delta > 0 ? "+" : delta < 0 ? "−" : "";
  const abs = Math.abs(delta);
  if (unit === "ratio" || unit === "pct") return `${sign}${metricAxisValue(abs, unit).toFixed(2)}pp`;
  return `${sign}${Math.round(abs)}`;
}
