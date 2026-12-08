import type { MetricHistory } from "@/shared/api/financial";

export interface AlignedMetricSeries {
  name: string;
  values: (number | null)[];
}
export interface AlignedMetrics {
  periods: string[];
  series: AlignedMetricSeries[];
}

export function alignMetricSeries(histories: MetricHistory[]): AlignedMetrics {
  const periodSet = new Set<string>();
  for (const h of histories) for (const p of h.points) periodSet.add(p.period);
  const periods = [...periodSet].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  const indexOf = new Map(periods.map((p, i) => [p, i]));

  const series = histories.map((h) => {
    const values: (number | null)[] = periods.map(() => null);
    const byPeriod = new Map(h.points.map((p) => [p.period, p.value]));
    for (const [period, val] of byPeriod) {
      const idx = indexOf.get(period);
      if (idx !== undefined) values[idx] = val;
    }
    return { name: h.metric_key, values };
  });
  return { periods, series };
}
