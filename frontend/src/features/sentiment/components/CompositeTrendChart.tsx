import { useMemo } from "react";
import { EChart } from "@/shared/ui/EChart";
import { formatCnDate, useIsNarrowViewport } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { MetricSeries } from "@/shared/api/industryResearch";

/**
 * 综合指数近一年走势（hero 下方的折线面板）—— 让普通用户**一眼**看出情绪冷热的起伏。
 *
 * 取数：`GET /api/v1/metrics/series?scope_key=market&metric_key=market_sentiment_composite&range=1y`
 * （S1.2 通用读面，composite 写面模块自己声明的官方读路；registry 驱动 + Redis 缓存，
 * 前端零统计）。与 hero 同一张 `industry_metrics` 表，故图上最后一个点与 hero 的
 * `asOf`/`value` 同源。
 *
 * 三条纪律（与整页一致）：
 *  - **断点不插值**：NULL 日（`below_publish_weight` / `insufficient_participants` / …）
 *    在主线上是缺口，绝不用前后值或 0 连接 —— 与写面「不删、不插值、不前向填充」同一条纪律；
 *  - **缺数可见**（Ruling 61）：tooltip 对 NULL 日报出 `missing_reason` 原因码，不只给断点；
 *  - **诚实退化**：读失败 / 窗口空 / 全 NULL 都给文字说明，**不画空图、不给假平线**。
 *
 * 版式：**平面 + 发丝分隔**（`sent-module` 同款），不是 hero 那种卡片 —— 批准稿
 * 「只有 hero 是卡片」对本页仍然成立。
 */

export interface CompositeTrendChartProps {
  data: MetricSeries | undefined;
  isLoading: boolean;
  isError: boolean;
}

export function CompositeTrendChart({ data, isLoading, isError }: CompositeTrendChartProps) {
  const { colors } = useTheme();
  const narrow = useIsNarrowViewport();

  const points = useMemo(() => data?.points ?? [], [data]);
  const validCount = useMemo(() => points.filter((p) => p.value != null).length, [points]);
  const nullCount = points.length - validCount;
  const latestIdx = points.length - 1 - points.slice().reverse().findIndex((p) => p.value != null);

  const option = useMemo(() => {
    const periods = points.map((p) => p.period);
    // NULL 保持 null：主线上是缺口（断点 = 当日未发布），不做任何填充。
    const values = points.map((p) => p.value);
    const latest = latestIdx >= 0 && latestIdx < points.length ? points[latestIdx] : null;

    return {
      animation: false,
      legend: { show: false },
      grid: { left: 44, right: 48, top: 28, bottom: 64 },
      tooltip: {
        trigger: "axis",
        formatter: (params: unknown) => {
          const list = params as Array<{ dataIndex: number }>;
          const first = list?.[0];
          const point = first != null ? points[first.dataIndex] : undefined;
          if (!point) return "";
          const head = `<b>${formatCnDate(point.period)}</b><br/>`;
          if (point.value == null) {
            return `${head}当日未发布（${point.missingReason ?? "原因未登记"}）`;
          }
          return `${head}综合指数 ${point.value.toFixed(2)}`;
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
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { formatter: "{value}" },
      },
      dataZoom: [
        { type: "inside", start: 0, end: 100 },
        { type: "slider", height: 18, bottom: 8 },
      ],
      series: [
        {
          type: "line",
          data: values,
          connectNulls: false,
          showSymbol: false,
          smooth: false,
          lineStyle: { width: 1.8, color: colors.accent },
          itemStyle: { color: colors.accent },
          areaStyle: {
            color: {
              type: "linear",
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: `${colors.accent}33` },
                { offset: 1, color: `${colors.accent}00` },
              ],
            },
          },
        },
        // 末个有效点单独描点 + 标值：普通用户第一眼要落在"现在在哪"，
        // 数字与 hero 的大数字同源同值。
        {
          type: "scatter",
          data: periods.map((_, i) => (i === latestIdx ? points[i].value : null)),
          symbolSize: 6,
          itemStyle: { color: colors.accent },
          z: 4,
          label: {
            show: latest != null,
            formatter: () => (latest?.value == null ? "" : latest.value.toFixed(1)),
            position: "top",
            color: colors.textSecondary,
            fontSize: 11,
          },
        },
      ],
    };
  }, [colors, points, latestIdx]);

  const hasDrawable = validCount > 0;

  return (
    <section className="sent-trend" data-testid="sentiment-composite-trend">
      <header className="sent-trend__head">
        <h3 className="sent-trend__title">综合指数近一年走势</h3>
        <span className="sent-trend__note">
          断点 = 当日未发布（成分不足或缺数），不插值 · 悬停查看逐日值
        </span>
      </header>

      {isLoading ? (
        <p className="sent-trend__state num" data-testid="sentiment-trend-loading">
          正在读取综合指数历史序列…
        </p>
      ) : isError ? (
        <p className="sent-trend__state num" data-testid="sentiment-trend-unavailable">
          综合指数走势暂不可得（GET
          /api/v1/metrics/series?scope_key=market&amp;metric_key=market_sentiment_composite
          失败或未登录）：本区不显示空图。
        </p>
      ) : !hasDrawable ? (
        <p className="sent-trend__state num" data-testid="sentiment-trend-empty">
          {points.length === 0
            ? "近一年窗口内没有综合指数行：不画空图。"
            : "近一年窗口内的综合指数全部未发布（value 均为 NULL）：不画空图、不画假平线。"}
        </p>
      ) : (
        <>
          <EChart option={option} height={narrow ? 250 : 320} />
          <p className="sent-trend__foot num" data-testid="sentiment-trend-foot">
            窗口 {points.length} 个交易日 · 有效 {validCount} · 未发布 {nullCount}
            {data?.sourceMismatch ? " · 源优先级不匹配（registry 未采纳库内源）" : ""}
            {data?.truncated ? " · 窗口打满行数上限（可能有更早点未返回）" : ""}
          </p>
        </>
      )}
    </section>
  );
}
