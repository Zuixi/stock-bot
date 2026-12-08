import type { ThemePalette } from "@/app/theme";
import type { SentimentRegimeSegment, SentimentRegimeTone } from "@/shared/api/limitUp";

export function regimeToneColor(tone: SentimentRegimeTone, c: ThemePalette): string {
  const map: Record<string, string> = {
    cold: c["sent-extreme-cold"],
    hot: c["sent-extreme-hot"],
    extreme: c.up,
    neutral: c.textSecondary,
  };
  return map[tone] ?? c.border;
}

export function withAlpha(hex: string, a: number): string {
  const h = hex.replace("#", "");
  if (h.length !== 6) return hex;
  const n = Number.parseInt(h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}

export function regimeBandData(
  segments: SentimentRegimeSegment[],
  dates: string[],
  colors: ThemePalette,
  opacity = 0.07,
): Array<Array<Record<string, unknown>>> {
  if (!dates.length) return [];
  const first = dates[0], last = dates[dates.length - 1];
  return segments
    .filter((s) => s.tone !== "muted" && s.to >= first && s.from <= last)
    .map((s) => [
      { xAxis: s.from < first ? first : s.from, itemStyle: { color: withAlpha(regimeToneColor(s.tone, colors), opacity) } },
      { xAxis: s.to > last ? last : s.to },
    ]);
}
