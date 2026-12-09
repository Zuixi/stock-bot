/** Shared numeric formatting helpers for pages & features (keeps data-display formatting DRY in shared/ui). */

export function fmtFixed(v: number | null | undefined, digits = 2, suffix = ""): string {
  if (v == null || !Number.isFinite(v)) return "--";
  return `${v.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}${suffix}`;
}

export function fmtSigned(v: number | null | undefined, digits = 1, suffix = "%"): string {
  if (v == null || !Number.isFinite(v)) return "--";
  const sign = v > 0 ? "+" : "";
  return `${sign}${v.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}${suffix}`;
}

export function fmtYi(v: number | null | undefined, digits = 2): string {
  if (v == null || !Number.isFinite(v)) return "--";
  return `${v.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}亿`;
}

export function fmtMultiple(v: number | null | undefined, digits = 1): string {
  return fmtFixed(v, digits, "x");
}

export function fmtRatioX(v: number | null | undefined, digits = 2): string {
  return fmtFixed(v, digits, "×");
}
