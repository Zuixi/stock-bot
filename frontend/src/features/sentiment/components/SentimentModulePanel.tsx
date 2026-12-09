import { memo, useRef } from "react";
import type { MetricLatest } from "@/shared/api/industryResearch";
import type { SentimentPercentileField, SentimentTrendPoint, SentimentTrends } from "@/shared/api/limitUp";
import { formatCnDate } from "@/shared/ui";
import { formatMetricValue, formatQuantile, FREQ_LABEL } from "../metricFormat";
import type { SentimentModule, SentimentPercentileRow, SentimentRow } from "../moduleTable";
import type { TrackedMetricTarget } from "./MetricTrackDrawer";

function PercentileChip({ field, trends }: { field: SentimentPercentileField; trends?: SentimentTrends | null }) {
  if (!trends) {
    return <span className="sent-pct sent-pct--none num" data-testid={`sentiment-pct-unavailable-${field}`}>历史分位未取到（/market/sentiment/trends 未就绪）</span>;
  }
  if (trends.insufficientHistory || !trends.percentile) {
    return (
      <span className="sent-pct sent-pct--none num" data-testid={`sentiment-pct-insufficient-${field}`}>
        样本不足（近 {trends.window.samples} 个交易日 · 不足 60 个有效样本不给分位）
      </span>
    );
  }
  const p = trends.percentile[field];
  if (!p) return <span className="sent-pct sent-pct--none num" data-testid={`sentiment-pct-${field}`}>无有效样本</span>;
  return (
    <span className="sent-pct num" data-testid={`sentiment-pct-${field}`}>
      <span className="sent-pct__q">
        P25 {formatQuantile(p.p25, field)} / P50 {formatQuantile(p.p50, field)} / P75 {formatQuantile(p.p75, field)}
      </span>
      <span className="sent-pct__window">
        近 {p.sampleCount} 交易日分位（{p.from ? formatCnDate(p.from) : "--"} 至 {p.to ? formatCnDate(p.to) : "--"}）
      </span>
    </span>
  );
}

function pointValue(point: SentimentTrendPoint | null, field: SentimentPercentileField): string {
  if (!point) return "--";
  if (field === "zt_count") return formatMetricValue(point.ztCount, "家");
  const v = field === "broken_rate" ? point.brokenRate : point.promo1to2;
  return v == null ? "--" : `${(v * 100).toFixed(2)}%`;
}

const MetricRowView = memo(function MetricRowView({ row, metric, metricsPending, trends, onTrack, onPrefetch }: {
  row: Extract<SentimentRow, { kind: "metric" }>;
  metric: MetricLatest | undefined;
  metricsPending: boolean;
  trends?: SentimentTrends | null;
  onTrack?: (target: TrackedMetricTarget) => void;
  onPrefetch?: (metricKey: string, kind: "industry_metric" | "sentiment_daily") => void;
}) {
  const hoverTimer = useRef<number | null>(null);
  const value = metric?.value ?? null;
  const label = metric?.name ?? row.label;
  const metaLine = [
    metric?.asOf ? `数据截至 ${formatCnDate(metric.asOf)}` : "无口径日",
    metric?.freq ? FREQ_LABEL[metric.freq] ?? metric.freq : null,
    metric?.caliberVersion ? `口径 ${metric.caliberVersion}` : null,
  ].filter(Boolean).join(" · ");

  const triggerTrack = () =>
    onTrack?.({
      kind: "industry_metric",
      metricKey: row.metricKey,
      label,
      unit: metric?.unit,
      caliberText: row.caliber?.text ?? metric?.description ?? null,
    });

  const handleMouseEnter = () => {
    if (!onPrefetch) return;
    hoverTimer.current = window.setTimeout(() => onPrefetch(row.metricKey, "industry_metric"), 120);
  };
  const handleMouseLeave = () => {
    if (hoverTimer.current != null) {
      window.clearTimeout(hoverTimer.current);
      hoverTimer.current = null;
    }
  };

  return (
    <>
      <tr
        className={`sent-row${onTrack ? " sent-row--clickable" : ""}`}
        data-testid={`sentiment-metric-${row.metricKey}`}
        onClick={onTrack ? triggerTrack : undefined}
        onMouseEnter={handleMouseEnter}
        onMouseLeave={handleMouseLeave}
      >
        <td className="sent-cell-label">
          <span>{label}</span>
          {onTrack ? (
            <button
              type="button"
              className="sent-track-btn"
              data-testid={`sentiment-track-${row.metricKey}`}
              onClick={(e) => { e.stopPropagation(); triggerTrack(); }}
            >
              走势 ↗
            </button>
          ) : null}
        </td>
        <td className="sent-cell-value num">
          <span className="sent-value num">{formatMetricValue(value, metric?.unit)}</span>
          {value == null ? (
            <span className="sent-missing" data-testid={`sentiment-missing-${row.metricKey}`}>
              {metricsPending ? "读取中…"
                : metric === undefined ? "该 metric_key 未在 /metrics/latest 返回"
                : `${metric.missingReason ?? "missing_reason 未登记"}${metric.coverage == null ? "" : ` · 覆盖率 ${metric.coverage}`}`}
            </span>
          ) : null}
          {row.percentileField ? <PercentileChip field={row.percentileField} trends={trends} /> : null}
        </td>
        <td className="sent-cell-meta num">
          <span className="sent-meta__line">{metaLine}</span>
          {metric?.asOfSource === "period" ? <span className="sent-flag">PIT 缺发布时刻，按 period</span> : null}
        </td>
      </tr>
      {row.caliber ? (
        <tr className="sent-caliber-row">
          <td colSpan={3} data-testid={`sentiment-caliber-${row.caliber.id}`}>
            <span className="sent-caliber__src">{row.caliber.source}</span>
            <span className="sent-caliber__text">{row.caliber.text}</span>
          </td>
        </tr>
      ) : null}
    </>
  );
});

const PercentileRowView = memo(function PercentileRowView({ row, trends, onTrack, onPrefetch }: {
  row: SentimentPercentileRow;
  trends?: SentimentTrends | null;
  onTrack?: (target: TrackedMetricTarget) => void;
  onPrefetch?: (metricKey: string, kind: "industry_metric" | "sentiment_daily") => void;
}) {
  const hoverTimer = useRef<number | null>(null);
  const series = trends?.series ?? [];
  const last = series.length > 0 ? series[series.length - 1] : null;
  const triggerTrack = () =>
    onTrack?.({
      kind: "sentiment_daily",
      metricKey: row.field,
      label: row.label,
      unit: row.field === "zt_count" ? "家" : "%",
      caliberText: row.note,
    });
  return (
    <tr
      className={`sent-row${onTrack ? " sent-row--clickable" : ""}`}
      data-testid={`sentiment-percentile-row-${row.field}`}
      onClick={onTrack ? triggerTrack : undefined}
      onMouseEnter={() => {
        if (!onPrefetch) return;
        hoverTimer.current = window.setTimeout(() => onPrefetch(row.field, "sentiment_daily"), 120);
      }}
      onMouseLeave={() => {
        if (hoverTimer.current != null) {
          window.clearTimeout(hoverTimer.current);
          hoverTimer.current = null;
        }
      }}
    >
      <td className="sent-cell-label">
        {row.label}<span className="sent-tag">仅分位</span>
        {onTrack ? (
          <button
            type="button"
            className="sent-track-btn"
            data-testid={`sentiment-track-${row.field}`}
            onClick={(e) => { e.stopPropagation(); triggerTrack(); }}
          >
            走势 ↗
          </button>
        ) : null}
      </td>
      <td className="sent-cell-value num">
        <span className="sent-value num">{pointValue(last, row.field)}</span>
        {last ? <span className="sent-missing">{formatCnDate(last.tradeDate)}</span> : null}
        <PercentileChip field={row.field} trends={trends} />
      </td>
      <td className="sent-cell-meta num"><span>{row.note}</span></td>
    </tr>
  );
});

export interface SentimentModulePanelProps {
  module: SentimentModule;
  metrics: Map<string, MetricLatest>;
  metricsPending?: boolean;
  trends?: SentimentTrends | null;
  onTrackMetric?: (target: TrackedMetricTarget) => void;
  onPrefetchMetric?: (metricKey: string, kind: "industry_metric" | "sentiment_daily") => void;
}

export const SentimentModulePanel = memo(function SentimentModulePanel({
  module,
  metrics,
  metricsPending = false,
  trends,
  onTrackMetric,
  onPrefetchMetric,
}: SentimentModulePanelProps) {
  const tableRows = module.rows.filter((r): r is Exclude<SentimentRow, { kind: "unbuilt" }> => r.kind !== "unbuilt");
  const unbuilt = module.rows.filter((r): r is Extract<SentimentRow, { kind: "unbuilt" }> => r.kind === "unbuilt");
  return (
    <section className="sent-module" id={`sentiment-module-${module.key}`} data-testid={`sentiment-module-${module.key}`}>
      <header className="sent-module__head">
        <h3 className="sent-module__title">{module.title}</h3>
        <p className="sent-module__question">{module.question}</p>
      </header>
      {module.note ? <p className="sent-module__note">{module.note}</p> : null}
      {tableRows.length > 0 ? (
        <table className="sent-table">
          <thead>
            <tr>
              <th scope="col">指标（点击查看连续走势图）</th>
              <th scope="col" className="sent-th--num">数值</th>
              <th scope="col">窗口 / 新鲜度</th>
            </tr>
          </thead>
          <tbody>
            {tableRows.map((row) =>
              row.kind === "metric"
                ? <MetricRowView key={row.metricKey} row={row} metric={metrics.get(row.metricKey)} metricsPending={metricsPending} trends={trends} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />
                : <PercentileRowView key={row.field} row={row} trends={trends} onTrack={onTrackMetric} onPrefetch={onPrefetchMetric} />,
            )}
          </tbody>
        </table>
      ) : null}
      {unbuilt.map((row) => (
        <div className="sent-unbuilt" key={row.ruling} data-testid={`sentiment-unbuilt-${module.key}`}>
          <p className="sent-unbuilt__head"><span className="sent-unbuilt__tag">{row.ruling}</span>{row.headline}</p>
          <p className="sent-unbuilt__detail">{row.detail}</p>
        </div>
      ))}
    </section>
  );
});
