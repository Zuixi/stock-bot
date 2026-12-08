const DASH = "—";

export const fmtYi = (v: number | null | undefined, digits = 2): string =>
  v == null ? DASH : `${(v / 1e8).toFixed(digits)}亿`;
export const fmtSignedYi = (v: number | null | undefined, digits = 2): string =>
  v == null ? DASH : `${v > 0 ? "+" : ""}${(v / 1e8).toFixed(digits)}亿`;
export const fmtWanYi = (v: number | null | undefined): string =>
  v == null ? DASH : `${(v / 1e4).toFixed(2)}亿`;
export const fmtWanGu = (v: number | null | undefined): string =>
  v == null ? DASH : `${v.toFixed(0)}万股`;
export const fmtYiGu = (v: number | null | undefined): string =>
  v == null ? DASH : `${(v / 1e4).toFixed(2)}亿股`;
export const fmtNorthYi = (v: number | null | undefined): string =>
  v == null ? DASH : `${v > 0 ? "+" : ""}${(v / 1e4).toFixed(2)}亿`;
export const fmtTurnoverYi = fmtWanYi;
export const fmtFixed = (v: number | null | undefined, digits = 2, suffix = "", empty = "--"): string =>
  v == null ? empty : `${v.toFixed(digits)}${suffix}`;

export function fmtAmountParts(amountQian: number | null | undefined): { value?: string; unit?: string } {
  if (amountQian == null) return {};
  const yuan = amountQian * 1e3;
  return Math.abs(yuan) >= 1e12
    ? { value: (yuan / 1e12).toFixed(2), unit: "万亿" }
    : { value: (yuan / 1e8).toFixed(2), unit: "亿" };
}

export function fmtRelativeTime(iso: string, now: number = Date.now()): string {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return DASH;
  const diffSec = Math.round((t - now) / 1000);
  const abs = Math.abs(diffSec);
  const rtf = new Intl.RelativeTimeFormat("zh", { numeric: "auto" });
  const units: Array<[number, Intl.RelativeTimeFormatUnit, number]> = [
    [60, "second", 1], [3600, "minute", 60], [86400, "hour", 3600],
    [86400 * 30, "day", 86400], [86400 * 365, "month", 86400 * 30],
  ];
  for (const [limit, unit, div] of units) {
    if (abs < limit) return rtf.format(Math.round(diffSec / div), unit);
  }
  return rtf.format(Math.round(diffSec / (86400 * 365)), "year");
}

export { formatCnDate } from "@/shared/ui/date";
