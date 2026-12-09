import { useState } from "react";
import { Card, Segmented, Spin } from "antd";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { fetchSectors } from "@/shared/api/market";
import { hexLerp } from "./DistributionChart";
import { EChart } from "@/shared/ui/EChart";
import { ensureTreemapCharts } from "@/shared/ui/echartsExtra";
import { FreshnessNote } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { ThemePalette } from "@/app/theme";
import { useMarketPolling } from "../hooks/useMarketPolling";

const heatColor = (pct: number, c: ThemePalette) =>
  hexLerp(c.border, pct >= 0 ? c.up : c.down, Math.min(1, Math.abs(pct) / 5));

export interface SectorHeatmapProps {
  /** 上一交易日（来自 `/market/panorama`）；有值才给"昨日"切换，缺失不假装可回看。 */
  previousDate?: string | null;
  /** 可选前置控件（供组合热力图切换「个股+板块 / 仅行业板块」）。 */
  extraPrefix?: React.ReactNode;
}

export function SectorHeatmap({ previousDate, extraPrefix }: SectorHeatmapProps) {
  ensureTreemapCharts();
  const navigate = useNavigate();
  const { colors } = useTheme();
  const { refetchInterval } = useMarketPolling();
  const [mode, setMode] = useState<"today" | "prev">("today");
  const date = mode === "prev" ? previousDate ?? undefined : undefined;
  const { data: sectors, isLoading } = useQuery({
    queryKey: ["market", "sectors", date ?? "latest"],
    queryFn: () => fetchSectors(date),
    staleTime: 5 * 60_000,
    refetchInterval: date ? false : refetchInterval,
    enabled: mode === "today" || Boolean(previousDate),
  });

  const option = {
    tooltip: {
      formatter: (params: any) => {
        const d = params?.data;
        if (!d || d.changePercent == null || d.name == null) return "";
        const sign = d.changePercent > 0 ? "+" : "";
        const leaders = (d.topStocks ?? []).slice(0, 2)
          .map((s: { name: string; changePercent: number }) =>
            s.changePercent == null ? s.name : `${s.name} ${s.changePercent > 0 ? "+" : ""}${s.changePercent.toFixed(2)}%`)
          .join("、");
        return `<b>${d.name}</b><br/>涨跌: ${sign}${d.changePercent.toFixed(2)}%<br/>市值: ${d.value == null ? "—" : (d.value / 1e12).toFixed(2)}万亿 · ${d.stockCount ?? "—"} 只<br/>${leaders ? `领涨: ${leaders}` : ""}`;
      },
    },
    series: [{
      type: "treemap" as const, roam: false, breadcrumb: { show: false }, nodeClick: false,
      label: {
        show: true,
        formatter: (params: any) => {
          const d = params?.data;
          if (!d || d.changePercent == null || d.name == null) return "";
          const cls = Math.abs(d.changePercent) < 0.8 ? "Dark" : "";
          return `{name${cls}|${d.name}}\n{val${cls}|${d.changePercent > 0 ? "+" : ""}${d.changePercent.toFixed(2)}%}`;
        },
        rich: {
          name: { fontSize: 13, color: "#fff", lineHeight: 20 },
          val: { fontSize: 11, color: "rgba(255,255,255,0.85)", lineHeight: 18 },
          nameDark: { fontSize: 13, color: colors.textPrimary, lineHeight: 20 },
          valDark: { fontSize: 11, color: colors.textSecondary, lineHeight: 18 },
        },
      },
      data: (sectors?.items ?? []).map((s) => ({
        name: s.name, value: s.totalMarketCap, changePercent: s.changePercent,
        stockCount: s.stockCount, topStocks: s.topStocks,
        itemStyle: { color: heatColor(s.changePercent, colors) },
      })),
    }],
  };

  return (
    <Card
      title="板块热力图" size="small"
      extra={
        <span style={{ display: "inline-flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          {extraPrefix}
          {previousDate ? (
            <Segmented<"today" | "prev"> size="small" value={mode} onChange={setMode} options={[{ label: "今日", value: "today" }, { label: "昨日", value: "prev" }]} />
          ) : null}
          <span onClick={() => navigate("/market/hot-sectors/industry")} style={{ fontSize: 12, color: colors.accent, cursor: "pointer" }}>查看全部 ›</span>
        </span>
      }
    >
      <Spin spinning={isLoading}>
        <FreshnessNote asOf={sectors?.asOf} quality={sectors?.asOfQuality} />
        <EChart
          option={option} height={300}
          onEvents={{
            click: (params: unknown) => {
              const name = (params as { data?: { name?: string } }).data?.name;
              if (name) navigate(`/market/hot-sectors/industry?board=${encodeURIComponent(name)}`);
            },
          }}
        />
      </Spin>
    </Card>
  );
}
