import { useMemo } from "react";
import { EChart } from "@/shared/ui/EChart";
import { useIsNarrowViewport } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { TrendSeries } from "@/shared/api/industryResearch";

const dot = (c: string) =>
  `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${c};margin-right:6px"></span>`;

export function PriceCostChart({ trend, height = 296 }: { trend: TrendSeries | undefined; height?: number }) {
  const { colors } = useTheme();
  const narrow = useIsNarrowViewport();

  const option = useMemo(() => {
    if (!trend) return null;
    const labels = Object.keys(trend.series);
    const priceLabel = labels.find((k) => k.includes("生猪")) ?? labels[0];
    const costLabel = labels.find((k) => k !== priceLabel) ?? labels[1];

    return {
      animationDuration: 700,
      grid: { left: narrow ? 34 : 44, right: narrow ? 8 : 16, top: narrow ? 44 : 36, bottom: narrow ? 22 : 26 },
      legend: {
        top: 2,
        ...(narrow ? { left: 0, itemWidth: 12 } : { right: 8, itemWidth: 14 }),
        itemHeight: 2.5,
        icon: "rect",
        textStyle: { color: colors.textSecondary, fontSize: narrow ? 11 : 12 },
      },
      tooltip: {
        trigger: "axis",
        backgroundColor: colors.bgElevated,
        borderColor: colors.border,
        textStyle: { color: colors.textPrimary, fontSize: 12.5 },
        formatter: (params: unknown) => {
          const list = params as { axisValue: string; value: number | null; seriesName: string; color: string }[];
          const price = list[0]?.value, cost = list[1]?.value;
          const diff = price != null && cost != null ? price - cost : null;
          const diffColor = diff != null && diff >= 0 ? colors.up : colors.down;
          const diffLine = diff == null ? "" : `<br/>${dot(diffColor)}头均盈亏 ≈ <b style="color:${diffColor}">${diff >= 0 ? "+" : ""}${(diff * 115).toFixed(0)}</b> 元/头`;
          return `<b>${list[0]?.axisValue ?? ""}</b>` + list.map((p) => `<br/>${dot(p.color)}${p.seriesName} <b>${p.value?.toFixed(2) ?? "—"}</b> 元/kg`).join("") + diffLine;
        },
      },
      xAxis: { type: "category", boundaryGap: false, data: trend.periods, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { fontSize: 11, interval: 5 } },
      yAxis: { type: "value", scale: true, axisLine: { show: false }, axisTick: { show: false }, axisLabel: { fontSize: 11 } },
      series: [
        {
          name: priceLabel,
          type: "line",
          smooth: 0.3,
          symbol: "none",
          data: trend.series[priceLabel] ?? [],
          lineStyle: { width: 2.5, color: colors.primary },
          itemStyle: { color: colors.primary },
          areaStyle: {
            color: {
              type: "linear", x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [{ offset: 0, color: `${colors.primary}1a` }, { offset: 1, color: `${colors.primary}00` }],
            },
          },
          markPoint: {
            data: [{ type: "min", name: "周期低点" }],
            symbol: "pin",
            symbolSize: 44,
            itemStyle: { color: colors.up },
            label: { color: "#fff", fontSize: 10, formatter: (p: { value: number }) => p.value?.toFixed(1) },
          },
        },
        {
          name: costLabel,
          type: "line",
          smooth: 0.3,
          symbol: "none",
          data: trend.series[costLabel] ?? [],
          lineStyle: { width: 2, type: [4, 3], color: "#fa8c16" },
          itemStyle: { color: "#fa8c16" },
        },
      ],
    };
  }, [trend, colors, narrow]);

  return option ? <EChart option={option} height={narrow && height === 296 ? 240 : height} /> : null;
}
