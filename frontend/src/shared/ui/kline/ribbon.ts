import type { KLinePoint } from "@/shared/types";
import { fmtAmount, fmtChangePct, fmtVolume, type MaKey } from "./klineMath";

export interface RibbonRow {
  date: string;
  open: string;
  high: string;
  low: string;
  close: string;
  changePct: string;
  volume: string;
  amount: string;
}

export function ribbonRow(points: KLinePoint[], index: number): RibbonRow | null {
  if (!Number.isInteger(index) || index < 0 || index >= points.length) return null;
  const p = points[index];
  const prevClose = index > 0 ? points[index - 1].close : undefined;
  return {
    date: p.date, open: p.open.toFixed(2), high: p.high.toFixed(2), low: p.low.toFixed(2), close: p.close.toFixed(2),
    changePct: fmtChangePct(p.close, prevClose), volume: fmtVolume(p.volume), amount: fmtAmount(p.amount),
  };
}

export function maValuesAt(
  maSeries: Partial<Record<MaKey, (number | null)[]>>,
  visible: MaKey[],
  index: number,
): Record<string, string> {
  const out: Record<string, string> = {};
  const valid = Number.isInteger(index) && index >= 0;
  for (const key of visible) {
    const v = valid ? maSeries[key]?.[index] : undefined;
    out[key] = v == null ? "--" : v.toFixed(2);
  }
  return out;
}
