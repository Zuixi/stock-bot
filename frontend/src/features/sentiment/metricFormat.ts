import type { SentimentPercentileField } from "@/shared/api/limitUp";

const UNIT_PRECISION: Record<string, number> = {
  "%": 2, 倍: 2, 分: 2, 亿元: 2, 亿份: 2, 万股: 2, 家: 0, 板: 0,
};

export function formatMetricValue(value: number | null | undefined, unit: string | null | undefined): string {
  if (value == null || Number.isNaN(value)) return "--";
  const suffix = unit ?? "";
  return `${value.toFixed(UNIT_PRECISION[suffix] ?? 2)}${suffix}`;
}

export function fmtNum(value: number | null | undefined, digits = 2, suffix = ""): string {
  if (value == null || Number.isNaN(value)) return "--";
  return `${value.toFixed(digits)}${suffix}`;
}

export function fmtSigned(value: number | null | undefined, digits = 2, suffix = ""): string {
  if (value == null || Number.isNaN(value)) return "--";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(digits)}${suffix}`;
}

export const PERCENTILE_FIELD_IS_RATIO: Record<SentimentPercentileField, boolean> = {
  zt_count: false, broken_rate: true, promo_1to2: true,
};

export function formatQuantile(value: number | null | undefined, field: SentimentPercentileField): string {
  if (value == null) return "--";
  return PERCENTILE_FIELD_IS_RATIO[field] ? `${(value * 100).toFixed(2)}%` : `${Math.round(value)}`;
}

export const FREQ_LABEL: Record<string, string> = {
  daily: "日频", weekly: "周度", monthly: "月频", quarterly: "季度", event: "事件驱动",
};
