import { useMemo } from "react";
import { EChart } from "@/shared/ui/EChart";
import { formatCnDate, useIsNarrowViewport } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { MetricSeries } from "@/shared/api/industryResearch";
import type { BenchmarkPoint } from "../api";
import { fmtNum } from "../metricFormat";

export type TrendRange = "60d" | "1y" | "3y" | "all";
export type BenchmarkOverlay = "none" | "000300.SH" | "399006.SZ" | "000001.SH";

const RANGE_OPTIONS: Array<{ value: TrendRange; label: string }> = [
  { value: "60d", label: "60日" },
  { value: "1y", label: "近1年" },
  { value: "3y", label: "近3年" },
  { value: "all", label: "全部" },
];

const BENCHMARK_OPTIONS: Array<{ value: BenchmarkOverlay; label: string }> = [
  { value: "none", label: "单轴" },
  { value: "000300.SH", label: "沪深300" },
  { value: "399006.SZ", label: "创业板指" },
  { value: "000001.SH", label: "上证指数" },
];

export interface CompositeTrendChartProps {
  data: MetricSeries | undefined;
  isLoading: boolean;
  isFetching?: boolean;
  isError: boolean;
  range?: TrendRange;
  onRangeChange?: (r: TrendRange) => void;
  benchmark?: BenchmarkOverlay;
  benchmarkName?: string;
  benchmarkSeries?: BenchmarkPoint[];
  onBenchmarkChange?: (b: BenchmarkOverlay) => void;
}

export function CompositeTrendChart({
  data,
  isLoading,
  isFetching = false,
  isError,
  range = "1y",
  onRangeChange,
  benchmark = "none",
  benchmarkName,
  benchmarkSeries,
  onBenchmarkChange,
}: CompositeTrendChartProps) {
  const { colors } = useTheme();
  const narrow = useIsNarrowViewport();
  const chartHeight = narrow ? 250 : 320;

  const points = useMemo(() => data?.points ?? [], [data]);
  const validCount = useMemo(() => points.filter((p) => p.value != null).length, [points]);
  const nullCount = points.length - validCount;
  const latestIdx = points.length - 1 - points.slice().reverse().findIndex((p) => p.value != null);

  const benchByDate = useMemo(() => {
    const map = new Map<string, number | null>();
    for (const pt of benchmarkSeries ?? []) map.set(pt.period, pt.close);
    return map;
  }, [benchmarkSeries]);

  const showBench = benchmark !== "none" && benchByDate.size > 0;

  const option = useMemo(() => {
    const periods = points.map((p) => p.period);
    const values = points.map((p) => p.value);
    const benchVals = showBench ? periods.map((d) => benchByDate.get(d) ?? null) : [];
    const latest = latestIdx >= 0 && latestIdx < points.length ? points[latestIdx] : null;

    const yAxis: Array<Record<string, unknown>> = [
      { type: "value", scale: true, axisLabel: { formatter: "{value}" } },
    ];
    if (showBench) {
      yAxis.push({
        type: "value",
        scale: true,
        splitLine: { show: false },
        axisLabel: { formatter: "{value}" },
      });
    }

    const series: Array<Record<string, unknown>> = [
      {
        name: "市场情绪综合指数",
        type: "line",
        yAxisIndex: 0,
        data: values,
        connectNulls: false,
        showSymbol: false,
        smooth: false,
        sampling: points.length > 300 ? "lttb" : undefined,
        lineStyle: { width: 1.9, color: colors.accent },
        itemStyle: { color: colors.accent },
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { type: "dashed", width: 1, opacity: 0.55 },
          label: { show: false },
          data: [
            { yAxis: 90, lineStyle: { color: colors["sent-extreme-hot"] } },
            { yAxis: 50, lineStyle: { color: colors.textSecondary } },
            { yAxis: 10, lineStyle: { color: colors["sent-extreme-cold"] } },
          ],
        },
        areaStyle: {
          color: {
            type: "linear",
            x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [
              { offset: 0, color: `${colors.accent}2e` },
              { offset: 1, color: `${colors.accent}00` },
            ],
          },
        },
      },
      {
        type: "scatter",
        yAxisIndex: 0,
        data: periods.map((_, i) => (i === latestIdx ? points[i].value : null)),
        symbolSize: 6,
        itemStyle: { color: colors.accent },
        z: 4,
        label: {
          show: latest != null,
          formatter: () => (latest?.value == null ? "" : fmtNum(latest.value, 1)),
          position: "top",
          color: colors.textSecondary,
          fontSize: 11,
        },
      },
    ];

    if (showBench) {
      series.push({
        name: benchmarkName ?? benchmark,
        type: "line",
        yAxisIndex: 1,
        data: benchVals,
        connectNulls: true,
        showSymbol: false,
        smooth: false,
        lineStyle: { width: 1.3, type: "dashed", color: colors.textSecondary },
        itemStyle: { color: colors.textSecondary },
      });
    }

    return {
      animation: false,
      legend: { show: showBench, top: 0, right: 8, textStyle: { fontSize: 11 } },
      // Fixed grid margins prevent horizontal/vertical plot shift when toggling benchmark overlay.
      grid: { left: 44, right: 56, top: 32, bottom: 60 },
      tooltip: {
        trigger: "axis",
        formatter: (params: unknown) => {
          const list = params as Array<{ dataIndex: number }>;
          const first = list?.[0];
          const point = first != null ? points[first.dataIndex] : undefined;
          if (!point) return "";
          const head = `<b>${formatCnDate(point.period)}</b><br/>`;
          const sentLine = point.value == null
            ? `当日未发布（${point.missingReason ?? "原因未登记"}）`
            : `综合指数 ${fmtNum(point.value, 2)}`;
          if (!showBench) return `${head}${sentLine}`;
          const bv = benchByDate.get(point.period);
          const bmLine = bv == null ? "" : `<br/>${benchmarkName ?? benchmark} ${fmtNum(bv, 2)}`;
          return `${head}${sentLine}${bmLine}`;
        },
      },
      xAxis: {
        type: "category",
        data: periods,
        boundaryGap: false,
        axisLabel: {
          formatter: (v: string) => v.slice(5),
          interval: (index: number) =>
            index === periods.length - 1 ||
            index % Math.max(1, Math.ceil(periods.length / 6)) === 0,
          hideOverlap: true,
        },
      },
      yAxis,
      dataZoom: [
        { type: "inside", start: 0, end: 100 },
        { type: "slider", height: 18, bottom: 8 },
      ],
      series,
    };
  }, [colors, points, latestIdx, showBench, benchByDate, benchmark, benchmarkName]);

  const hasDrawable = validCount > 0;

  return (
    <section className="sent-trend" data-testid="sentiment-composite-trend">
      <header className="sent-trend__head">
        <h3 className="sent-trend__title">综合指数走势</h3>
        {onRangeChange ? (
          <div className="sent-seg" role="group" aria-label="走势窗口">
            {RANGE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                className={`sent-seg__btn${range === opt.value ? " sent-seg__btn--active" : ""}`}
                onClick={() => onRangeChange(opt.value)}
              >
                {opt.label}
              </button>
            ))}
          </div>
        ) : null}
        {onBenchmarkChange ? (
          <div className="sent-seg" role="group" aria-label="基准叠加">
            {BENCHMARK_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                className={`sent-seg__btn${benchmark === opt.value ? " sent-seg__btn--active" : ""}`}
                onClick={() => onBenchmarkChange(opt.value)}
              >
                {opt.label}
              </button>
            ))}
          </div>
        ) : null}
        <span className="sent-trend__note">
          断点 = 当日未发布（成分不足或缺数），不插值 · 悬停查看逐日值
        </span>
      </header>

      {isLoading && !hasDrawable ? (
        <div className="sent-chart-slot" style={{ minHeight: chartHeight }}>
          <p className="sent-trend__state num" data-testid="sentiment-trend-loading">
            正在读取综合指数历史序列…
          </p>
        </div>
      ) : isError && !hasDrawable ? (
        <p className="sent-trend__state num" data-testid="sentiment-trend-unavailable">
          综合指数走势暂不可得（GET
          /api/v1/metrics/series?scope_key=market&amp;metric_key=market_sentiment_composite
          失败或未登录）：本区不显示空图。
        </p>
      ) : !hasDrawable ? (
        <p className="sent-trend__state num" data-testid="sentiment-trend-empty">
          {points.length === 0
            ? "窗口内没有综合指数行：不画空图。"
            : "窗口内的综合指数全部未发布（value 均为 NULL）：不画空图、不画假平线。"}
        </p>
      ) : (
        <>
          <div
            className={`sent-chart-slot${isFetching ? " sent-fetching" : ""}`}
            style={{ minHeight: chartHeight }}
          >
            <EChart option={option} height={chartHeight} />
          </div>
          <p className="sent-trend__foot num" data-testid="sentiment-trend-foot">
            窗口 {points.length} 个交易日 · 有效 {validCount} · 未发布 {nullCount}
            {isFetching ? " · 更新窗口中…" : ""}
            {data?.sourceMismatch ? " · 源优先级不匹配（registry 未采纳库内源）" : ""}
            {data?.truncated ? " · 窗口打满行数上限（可能有更早点未返回）" : ""}
          </p>
        </>
      )}
    </section>
  );
}
