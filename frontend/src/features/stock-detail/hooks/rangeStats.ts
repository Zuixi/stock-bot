import type { KLinePoint } from "@/shared/types";

export const RANGE_WINDOW = 250;
export const RANGE_FETCH_DAYS = 3650;

export interface StockRangeStats {
  high52w: number;
  low52w: number;
  distanceToHigh: number;
  distanceToLow: number;
  positionPct: number;
}

export function computeStockRangeStats(points: KLinePoint[]): StockRangeStats | null {
  if (points.length < RANGE_WINDOW) return null;
  let high52w = Number.NEGATIVE_INFINITY;
  let low52w = Number.POSITIVE_INFINITY;
  for (const p of points.slice(-RANGE_WINDOW)) {
    if (Number.isFinite(p.high)) high52w = Math.max(high52w, p.high);
    if (Number.isFinite(p.low)) low52w = Math.min(low52w, p.low);
  }
  const price = points[points.length - 1]?.close;
  if (!Number.isFinite(high52w) || !Number.isFinite(low52w) || !Number.isFinite(price) || high52w <= low52w) {
    return null;
  }
  return {
    high52w,
    low52w,
    distanceToHigh: ((price - high52w) / high52w) * 100,
    distanceToLow: ((price - low52w) / low52w) * 100,
    positionPct: Math.min(100, Math.max(0, ((price - low52w) / (high52w - low52w)) * 100)),
  };
}
