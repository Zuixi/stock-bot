import { useMemo } from "react";
import { useElementWidth } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { TrendSeries } from "@/shared/api/industryResearch";

const PER_HEAD = 115;

export function CostScissorsChart({ trend, months = 24 }: { trend: TrendSeries | undefined; months?: number }) {
  const { colors } = useTheme();
  const { ref, width } = useElementWidth<HTMLDivElement>();

  const model = useMemo(() => {
    if (!trend) return null;
    const labels = Object.keys(trend.series);
    const priceLabel = labels.find((k) => k.includes("生猪")) ?? labels[0];
    const costLabel = labels.find((k) => k !== priceLabel) ?? labels[1];
    const prices = trend.series[priceLabel] ?? [];
    const costs = trend.series[costLabel] ?? [];
    const sliced: Array<{ period: string; gap: number }> = [];
    for (let i = Math.max(0, trend.periods.length - months); i < trend.periods.length; i += 1) {
      if (typeof prices[i] === "number" && typeof costs[i] === "number") {
        sliced.push({ period: trend.periods[i], gap: prices[i]! - costs[i]! });
      }
    }
    if (sliced.length < 2) return null;
    const maxAbs = Math.max(0.5, ...sliced.map((s) => Math.abs(s.gap)));
    return { sliced, last: sliced[sliced.length - 1], maxAbs };
  }, [trend, months]);

  if (!model) return null;
  const W = Math.max(160, width || 320), H = 96, PAD = 4, zero = H / 2;
  const { sliced, last, maxAbs } = model;
  const x = (i: number) => PAD + (i * (W - PAD * 2)) / (sliced.length - 1);
  const y = (gap: number) => H / 2 - (gap / maxAbs) * (H / 2 - PAD);
  const linePts = sliced.map((s, i) => `${x(i).toFixed(1)},${y(s.gap).toFixed(1)}`).join(" ");
  const areaPts = `${x(0).toFixed(1)},${zero} ${linePts} ${x(sliced.length - 1).toFixed(1)},${zero}`;
  const gapColor = last.gap >= 0 ? colors.up : colors.down;

  return (
    <div ref={ref} data-testid="cost-scissors" data-months={sliced.length}>
      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between", fontSize: 11.5, color: "var(--text-secondary)", marginBottom: 2 }}>
        <span>近 {sliced.length} 个月 · 生猪均价 − 行业成本</span>
        <span className="num" style={{ color: gapColor, fontWeight: 600 }} data-testid="cost-scissors-latest">
          {last.gap >= 0 ? "+" : ""}{last.gap.toFixed(2)} 元/kg · 头均 {(last.gap * PER_HEAD).toFixed(0)} 元
        </span>
      </div>
      <svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`价格与成本剪刀差：最新 ${last.gap.toFixed(2)} 元每公斤`}>
        <line x1={PAD} y1={zero} x2={W - PAD} y2={zero} stroke={colors.border} strokeDasharray="3 3" />
        <polygon points={areaPts} fill={gapColor} opacity={0.14} />
        <polyline points={linePts} fill="none" stroke={gapColor} strokeWidth={1.6} strokeLinejoin="round" />
        <circle cx={x(sliced.length - 1)} cy={y(last.gap)} r={2.6} fill={gapColor} />
      </svg>
    </div>
  );
}
