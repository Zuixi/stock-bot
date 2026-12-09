import { useMemo } from "react";
import { HeatMapOutlined, WarningOutlined } from "@ant-design/icons";
import { fmtFixed } from "@/shared/ui";
import { EChart } from "@/shared/ui/EChart";
import { ensureHeatmapCharts } from "@/shared/ui/echartsExtra";
import { useTheme } from "@/app/theme-context";
import type { RiskDashboardOut } from "@/shared/api/risk";

ensureHeatmapCharts();

interface CorrelationHeatmapCardProps {
  correlation: RiskDashboardOut["correlation"];
}

export function CorrelationHeatmapCard({ correlation }: CorrelationHeatmapCardProps) {
  const { colors } = useTheme();

  const heatmapOption = useMemo(() => {
    const labels = correlation.symbols.map((s, idx) => correlation.names[idx] || s);
    const data: Array<[number, number, number | null]> = [];
    for (let i = 0; i < correlation.matrix.length; i++) {
      for (let j = 0; j < correlation.matrix[i].length; j++) {
        data.push([j, i, correlation.matrix[i][j]]);
      }
    }
    return {
      tooltip: {
        position: "top",
        formatter: (p: { value: [number, number, number | null] }) => {
          const [x, y, val] = p.value;
          const a = labels[y] ?? "";
          const b = labels[x] ?? "";
          return `${a} × ${b}<br/>相关系数：<b class="num">${val != null ? fmtFixed(val, 2) : "—"}</b>`;
        },
      },
      grid: { left: 12, right: 16, top: 18, bottom: 52, containLabel: true },
      xAxis: {
        type: "category",
        data: labels,
        axisLabel: { rotate: 30, fontSize: 11 },
      },
      yAxis: {
        type: "category",
        data: labels,
        axisLabel: { fontSize: 11 },
      },
      visualMap: {
        min: -1,
        max: 1,
        calculable: false,
        orient: "horizontal",
        left: "center",
        bottom: 0,
        itemWidth: 12,
        itemHeight: 110,
        inRange: {
          color: [colors.down, colors.bgPanel, colors.up],
        },
        textStyle: { color: colors.textSecondary, fontSize: 11 },
      },
      series: [
        {
          type: "heatmap",
          data,
          label: {
            show: labels.length <= 10,
            fontSize: 10,
            formatter: (p: { value: [number, number, number | null] }) =>
              p.value[2] != null ? fmtFixed(p.value[2], 2) : "—",
          },
        },
      ],
    };
  }, [correlation, colors]);

  return (
    <section className="rk-panel">
      <div className="rk-panel__head">
        <h2 className="rk-panel__title">
          <HeatMapOutlined style={{ color: "var(--accent)" }} />
          <span>持仓相关性热力矩阵 ({correlation.window_days}D)</span>
        </h2>
        <span className="rk-panel__sub">
          高相关对 (≥0.70)：<strong className="num">{correlation.high_corr_pairs.length}</strong> 对
        </span>
      </div>

      {correlation.symbols.length >= 2 ? (
        <>
          <EChart option={heatmapOption} height={270} />
          {correlation.high_corr_pairs.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
              {correlation.high_corr_pairs.map((p) => (
                <span key={`${p.a}-${p.b}`} className="rk-badge rk-badge--warn num">
                  <WarningOutlined /> {p.a_name || p.a} × {p.b_name || p.b} ({fmtFixed(p.corr, 2)})
                </span>
              ))}
            </div>
          )}
        </>
      ) : (
        <div style={{ padding: 32, textAlign: "center", color: "var(--text-secondary)" }}>
          至少需要 2 只具足够历史行情的持仓标的才能计算相关性矩阵
        </div>
      )}
    </section>
  );
}
