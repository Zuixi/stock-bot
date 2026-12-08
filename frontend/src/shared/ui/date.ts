const DAY_MS = 86_400_000;
const dayPart = (iso: string) => (iso ?? "").slice(0, 10);

export function formatCnDate(iso: string): string {
  const [, month, day] = iso.split("-");
  return month && day ? `${Number(month)}月${Number(day)}日` : iso;
}

export function formatAsOfDate(iso: string): string {
  const [, month, day] = dayPart(iso).split("-");
  return month && day ? `${Number(month)}月${Number(day)}日` : iso;
}

export function daysAgoOf(iso: string, now: Date = new Date()): number | null {
  const target = Date.parse(`${dayPart(iso)}T00:00:00Z`);
  if (Number.isNaN(target)) return null;
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((today - target) / DAY_MS);
}

export function formatAsOf(iso: string, now: Date = new Date()): string {
  const date = formatAsOfDate(iso);
  const days = daysAgoOf(iso, now);
  return days === null || days <= 0 ? `${date}收盘` : `${date}收盘 · ${days}天前`;
}
