import { useEffect, useMemo, useRef, useState } from "react";
import { EChart } from "@/shared/ui/EChart";
import { ensureTreemapCharts } from "@/shared/ui/echartsExtra";
import { useElementWidth } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import { hexLerp } from "./components/DistributionChart";
import {
  buildTree, HEATMAP_AREA_OPTIONS,
  type HeatmapAreaKey, type HeatmapGroupKey, type HeatmapLeaf,
} from "./heatmapTree";
import {
  aggregateGroups, isAggregateLeaf, rectBudgetForWidth,
  type AggregateLeaf, type HeatmapGroupInput,
} from "./heatmapAggregate";
import type { HeatmapStockItem } from "@/shared/api/heatmap";
import type { ThemePalette } from "@/app/theme";
import { timeHeatmapPhase } from "./heatmapPerfProbe";

const heatColor = (pct: number, c: ThemePalette) =>
  hexLerp(c.bgPanel, pct >= 0 ? c.up : c.down, Math.min(1, Math.abs(pct) / 5));

function labelFormatter(params: unknown): string {
  const d = (params as { data?: HeatmapLeaf }).data;
  if (!d || d.pct_chg == null) return "";
  const pctText = `${d.pct_chg > 0 ? "+" : ""}${d.pct_chg.toFixed(1)}%`;
  return d.name ? `{n|${d.name}}\n{p|${pctText}}` : `{p|${pctText}}`;
}

function toGroupInputs(tree: (HeatmapLeaf | { name: string; children: HeatmapLeaf[] })[], group: HeatmapGroupKey): HeatmapGroupInput[] {
  if (group === "all" || group === "watchlist") return [{ aggKey: "all", children: tree as HeatmapLeaf[] }];
  return (tree as { name: string; children: HeatmapLeaf[] }[]).map((g) => ({ aggKey: `group:${g.name}`, children: g.children }));
}

interface Props {
  items: HeatmapStockItem[]; group: HeatmapGroupKey; area: HeatmapAreaKey;
  swNames: Map<string, string>; conceptNames: Map<string, string>;
  height?: number; onSymbolClick?: (symbol: string) => void;
  onAggregated?: (info: { rendered: number; aggregated: number; groups: number }) => void;
}

export function HeatmapTreemap({ items, group, area, swNames, conceptNames, height = 560, onSymbolClick, onAggregated }: Props) {
  ensureTreemapCharts();
  const { colors } = useTheme();
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(() => new Set());
  const onAggregatedRef = useRef(onAggregated);
  onAggregatedRef.current = onAggregated;
  const { ref: chartRef, width: chartWidth } = useElementWidth<HTMLDivElement>();

  const tree = useMemo(
    () => timeHeatmapPhase("buildTree", items.length, () => buildTree(items, group, area, swNames, conceptNames)),
    [items, group, area, swNames, conceptNames],
  );

  useEffect(() => { setExpanded(new Set()); }, [group]);

  const grouped = useMemo(
    () => timeHeatmapPhase("aggregate", items.length, () =>
      aggregateGroups(toGroupInputs(tree, group), expanded, chartWidth > 0 ? rectBudgetForWidth(chartWidth) : undefined),
    ),
    [tree, group, expanded, items.length, chartWidth],
  );

  const stats = useMemo(() => {
    let rendered = 0, aggregated = 0, groups = 0;
    for (const g of grouped) {
      rendered += g.children.length;
      for (const c of g.children) if (isAggregateLeaf(c)) { aggregated += c.aggCount; groups += 1; }
    }
    return { rendered, aggregated, groups };
  }, [grouped]);

  useEffect(() => { onAggregatedRef.current?.(stats); }, [stats]);

  const option = useMemo(() => {
    const paint = (leaf: HeatmapLeaf | AggregateLeaf) => ({
      ...leaf,
      itemStyle: {
        color: heatColor(leaf.pct_chg, colors), borderColor: colors.bgPage, borderWidth: 1,
        ...(isAggregateLeaf(leaf) ? { borderColor: colors.textSecondary, borderWidth: 1.2, borderType: "dashed" } : {}),
      },
    });
    const isFlat = grouped.length === 1 && grouped[0].aggKey === "all";
    const data = isFlat ? grouped[0].children.map(paint) : grouped.map((g) => ({
      name: g.aggKey.replace(/^group:/, ""), children: g.children.map(paint),
      label: { fontSize: 13, fontWeight: 600 as const, color: colors.textPrimary },
      upperLabel: { show: true, height: 22, color: colors.textPrimary },
      itemStyle: { color: colors.bgPanel, borderColor: colors.bgPage, borderWidth: 2 },
    }));
    const areaOpt = HEATMAP_AREA_OPTIONS.find((o) => o.key === area);
    return {
      animation: false,
      tooltip: {
        formatter: (params: unknown) => {
          const d = (params as { data?: HeatmapLeaf | AggregateLeaf }).data;
          if (!d || d.pct_chg == null) return "";
          const sign = d.pct_chg > 0 ? "+" : "";
          if (isAggregateLeaf(d)) {
            return `<b>${d.name}</b><br/>合计面积占本组 ${(d.aggAreaShare * 100).toFixed(1)}%<br/>涨跌幅（按面积加权平均）: ${sign}${d.pct_chg.toFixed(2)}%<br/>点击可展开这 ${d.aggCount} 只`;
          }
          const val = d.value == null ? "—" : d.value >= 1e8 ? `${(d.value / 1e8).toFixed(1)}亿${areaOpt?.unit ?? ""}` : `${(d.value / 1e4).toFixed(1)}万${areaOpt?.unit ?? ""}`;
          return `<b>${d.name}</b> (${d.symbol})<br/>涨跌: ${sign}${d.pct_chg.toFixed(2)}%<br/>${areaOpt?.label ?? "面积"}: ${val}`;
        },
      },
      series: [{
        type: "treemap" as const, roam: false, nodeClick: false, breadcrumb: { show: false }, width: "100%", height: "100%",
        upperLabel: { show: !isFlat, height: 22, color: colors.textPrimary, backgroundColor: colors.bgPanel },
        itemStyle: { borderColor: colors.bgPage, borderWidth: 1, gapWidth: 1 },
        label: { show: true, formatter: labelFormatter, rich: { n: { fontSize: 11, lineHeight: 14, color: colors.textPrimary }, p: { fontSize: 10, lineHeight: 12, color: colors.textSecondary } } },
        labelLayout: () => ({ hideOverlap: true }),
        data,
      }],
    };
  }, [grouped, colors, area]);

  return (
    <div ref={chartRef} style={{ width: "100%" }}>
      <EChart
        option={option} height={height}
        onEvents={{
          click: (params: unknown) => {
            const d = (params as { data?: HeatmapLeaf | AggregateLeaf }).data;
            if (!d) return;
            if (isAggregateLeaf(d)) {
              setExpanded((prev) => new Set(prev).add(d.aggKey));
              return;
            }
            if (d.symbol) onSymbolClick?.(d.symbol);
          },
        }}
      />
    </div>
  );
}
