import { useMemo, useState } from "react";
import { Drawer } from "antd";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { fetchMetricSeries } from "@/shared/api/industryResearch";
import { fetchSentimentMetric, isSentimentMetricKey } from "@/shared/api/limitUp";
import { EChart } from "@/shared/ui/EChart";
import { formatCnDate } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import { fmtNum, formatMetricValue, FREQ_LABEL } from "../metricFormat";
import type { TrendRange } from "./CompositeTrendChart";

export interface TrackedMetricTarget {
  kind: "industry_metric" | "sentiment_daily";
  metricKey: string;
  label: string;
  unit?: string | null;
  caliberText?: string | null;
}

const RANGES: Array<{ value: TrendRange; label: string; days: number }> = [
  { value: "60d", label: "60日", days: 60 },
  { value: "1y", label: "近1年", days: 250 },
  { value: "3y", label: "近3年", days: 500 },
  { value: "all", label: "全部", days: 500 },
];

function quantile(sorted: number[], p: number): number | null {
  if (!sorted.length) return null;
  const idx = Math.max(0, Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1));
  return sorted[idx];
}

export interface MetricTrackDrawerProps {
  target: TrackedMetricTarget | null;
  onClose: () => void;
}

export function MetricTrackDrawer({ target, onClose }: MetricTrackDrawerProps) {
  const { colors } = useTheme();
  const [range, setRange] = useState<TrendRange>("1y");
  const rangeDays = RANGES.find((r) => r.value === range)?.days ?? 250;

  const isDailyMetric = target?.kind === "sentiment_daily" && isSentimentMetricKey(target.metricKey);

  const seriesQuery = useQuery({
    queryKey: ["sentiment", "track-series", target?.metricKey, range],
    queryFn: () => fetchMetricSeries("market", target!.metricKey, range),
    enabled: Boolean(target && target.kind === "industry_metric"),
    placeholderData: keepPreviousData,
    staleTime: 10 * 60_000,
  });

  const dailyQuery = useQuery({
    queryKey: ["sentiment", "track-daily", target?.metricKey, rangeDays],
    queryFn: () => fetchSentimentMetric(target!.metricKey as "zt_count", rangeDays),
    enabled: Boolean(target && isDailyMetric),
    placeholderData: keepPreviousData,
    staleTime: 10 * 60_000,
  });

  const unit = target?.unit ?? seriesQuery.data?.unit ?? (isDailyMetric ? "家" : "");

  const normalized = useMemo(() => {
    if (!target) return { points: [] as Array<{ period: string; value: number | null; reason: string | null }>, freq: null as string | null, source: null as string | null };
    if (isDailyMetric && dailyQuery.data) {
      return {
        points: dailyQuery.data.series.map((p) => ({
          period: p.tradeDate,
          value: p.value,
          reason: p.lowSample ? "样本量偏小" : null,
        })),
        freq: "daily",
        source: "local_calc",
      };
    }
    return {
      points: (seriesQuery.data?.points ?? []).map((p) => ({
        period: p.period,
        value: p.value,
        reason: p.missingReason,
      })),
      freq: seriesQuery.data?.freq ?? null,
      source: seriesQuery.data?.source ?? null,
    };
  }, [target, isDailyMetric, dailyQuery.data, seriesQuery.data]);

  const stats = useMemo(() => {
    const valid = normalized.points
      .map((p) => p.value)
      .filter((v): v is number => v != null && !Number.isNaN(v));
    const sorted = [...valid].sort((a, b) => a - b);
    const latest = [...normalized.points].reverse().find((p) => p.value != null) ?? null;
    const latestPct = latest?.value != null && sorted.length >= 10
      ? (sorted.filter((v) => v <= latest.value!).length / sorted.length) * 100
      : null;
    return {
      validCount: valid.length,
      nullCount: normalized.points.length - valid.length,
      latest,
      latestPct,
      min: sorted[0] ?? null,
      p25: quantile(sorted, 25),
      p50: quantile(sorted, 50),
      p75: quantile(sorted, 75),
      max: sorted[sorted.length - 1] ?? null,
    };
  }, [normalized.points]);

  const option = useMemo(() => {
    const periods = normalized.points.map((p) => p.period);
    const values = normalized.points.map((p) => p.value);
    const markData: Array<Record<string, unknown>> = [];
    if (stats.p50 != null) {
      markData.push({ yAxis: stats.p50, name: "P50", lineStyle: { color: colors.textSecondary, type: "dashed" } });
    }
    if (stats.p75 != null) {
      markData.push({ yAxis: stats.p75, name: "P75", lineStyle: { color: colors["sent-extreme-hot"], type: "dotted" } });
    }
    if (stats.p25 != null) {
      markData.push({ yAxis: stats.p25, name: "P25", lineStyle: { color: colors["sent-extreme-cold"], type: "dotted" } });
    }
    return {
      animation: false,
      grid: { left: 52, right: 24, top: 24, bottom: 56 },
      tooltip: {
        trigger: "axis",
        formatter: (params: unknown) => {
          const list = params as Array<{ dataIndex: number }>;
          const pt = list?.[0] != null ? normalized.points[list[0].dataIndex] : undefined;
          if (!pt) return "";
          const head = `<b>${formatCnDate(pt.period)}</b><br/>`;
          if (pt.value == null) return `${head}当日缺失（${pt.reason ?? "无数据"}）`;
          return `${head}${target?.label ?? ""}：${formatMetricValue(pt.value, unit)}`;
        },
      },
      xAxis: {
        type: "category",
        data: periods,
        boundaryGap: false,
        axisLabel: { formatter: (v: string) => v.slice(5), hideOverlap: true },
      },
      yAxis: { type: "value", scale: true },
      dataZoom: [
        { type: "inside", start: 0, end: 100 },
        { type: "slider", height: 18, bottom: 8 },
      ],
      series: [
        {
          type: "line",
          data: values,
          connectNulls: false,
          showSymbol: normalized.points.length <= 45,
          smooth: false,
          sampling: normalized.points.length > 300 ? "lttb" : undefined,
          lineStyle: { width: 1.9, color: colors.accent },
          itemStyle: { color: colors.accent },
          markLine: markData.length > 0 ? { silent: true, symbol: "none", data: markData } : undefined,
          areaStyle: {
            color: {
              type: "linear",
              x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [
                { offset: 0, color: `${colors.accent}29` },
                { offset: 1, color: `${colors.accent}00` },
              ],
            },
          },
        },
      ],
    };
  }, [normalized.points, stats.p25, stats.p50, stats.p75, colors, target?.label, unit]);

  const loading = isDailyMetric ? dailyQuery.isPending : seriesQuery.isPending;
  const fetching = isDailyMetric ? dailyQuery.isFetching : seriesQuery.isFetching;
  const error = isDailyMetric ? dailyQuery.isError : seriesQuery.isError;

  return (
    <Drawer
      open={target != null}
      onClose={onClose}
      width={620}
      title={target ? `持续跟踪 · ${target.label}` : "指标走势"}
      destroyOnClose
    >
      {target ? (
        <div className="sent-drawer" data-testid="sentiment-metric-track-drawer">
          <div className="sent-drawer__top">
            <div className="sent-seg" role="group" aria-label="跟踪窗口">
              {RANGES.map((r) => (
                <button
                  key={r.value}
                  type="button"
                  className={`sent-seg__btn${range === r.value ? " sent-seg__btn--active" : ""}`}
                  onClick={() => setRange(r.value)}
                >
                  {r.label}
                </button>
              ))}
            </div>
            {isDailyMetric ? (
              <Link className="sent-drawer__link" to={`/market/sentiment/${target.metricKey}`}>
                打开完整指标详情页 →
              </Link>
            ) : null}
          </div>

          <div className="sent-drawer__kpis num">
            <div className="sent-mini-kpi">
              <span className="sent-mini-kpi__label">最新有效值</span>
              <strong className="sent-mini-kpi__val">{formatMetricValue(stats.latest?.value, unit)}</strong>
              <span className="sent-mini-kpi__sub">
                {stats.latest ? formatCnDate(stats.latest.period) : "无记录"}
              </span>
            </div>
            <div className="sent-mini-kpi">
              <span className="sent-mini-kpi__label">窗口分位</span>
              <strong className="sent-mini-kpi__val">
                {stats.latestPct == null ? "--" : `P${fmtNum(stats.latestPct, 1)}`}
              </strong>
              <span className="sent-mini-kpi__sub">有效 {stats.validCount} / 缺 {stats.nullCount}</span>
            </div>
            <div className="sent-mini-kpi">
              <span className="sent-mini-kpi__label">P25 / P50 / P75</span>
              <strong className="sent-mini-kpi__val">
                {formatMetricValue(stats.p50, unit)}
              </strong>
              <span className="sent-mini-kpi__sub">
                {formatMetricValue(stats.p25, unit)} ~ {formatMetricValue(stats.p75, unit)}
              </span>
            </div>
            <div className="sent-mini-kpi">
              <span className="sent-mini-kpi__label">区间极值</span>
              <strong className="sent-mini-kpi__val">{formatMetricValue(stats.max, unit)}</strong>
              <span className="sent-mini-kpi__sub">低点 {formatMetricValue(stats.min, unit)}</span>
            </div>
          </div>

          {loading && stats.validCount === 0 ? (
            <div className="sent-chart-slot" style={{ minHeight: 300 }}>
              <p className="sent-trend__state num">正在读取历史序列…</p>
            </div>
          ) : error && stats.validCount === 0 ? (
            <p className="sent-trend__state num">该指标历史序列暂不可得：不画空图。</p>
          ) : stats.validCount === 0 ? (
            <p className="sent-trend__state num">当前窗口内没有有效观测值：不画假平线。</p>
          ) : (
            <div
              className={`sent-drawer__chart sent-chart-slot${fetching ? " sent-fetching" : ""}`}
              style={{ minHeight: 300 }}
              data-testid="sentiment-track-chart"
            >
              <EChart option={option} height={300} />
              <p className="sent-trend__foot num">
                断点 = 缺失或源侧未更新，绝不插值 · 虚线依次为 P25 / P50 / P75
                {fetching ? " · 切换窗口中…" : ""}
              </p>
            </div>
          )}

          <div className="sent-drawer__meta num">
            <div>
              指标键：<code>{target.metricKey}</code>
              {normalized.freq ? ` · ${FREQ_LABEL[normalized.freq] ?? normalized.freq}` : ""}
              {normalized.source ? ` · 源 ${normalized.source}` : ""}
            </div>
            {target.caliberText ? <p className="sent-drawer__caliber">{target.caliberText}</p> : null}
          </div>
        </div>
      ) : null}
    </Drawer>
  );
}
