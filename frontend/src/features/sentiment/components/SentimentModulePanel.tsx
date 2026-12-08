import type { MetricLatest } from "@/shared/api/industryResearch";
import type { SentimentPercentileField, SentimentTrendPoint, SentimentTrends } from "@/shared/api/limitUp";
import { formatCnDate } from "@/shared/ui";
import { formatMetricValue, formatQuantile, FREQ_LABEL } from "../metricFormat";
import type { SentimentModule, SentimentPercentileRow, SentimentRow } from "../moduleTable";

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
      <span className="sent-pct__window">近 {p.sampleCount} 交易日分位（{p.from ?? "--"} 至 {p.to ?? "--"}）</span>
    </span>
  );
}

function pointValue(point: SentimentTrendPoint | null, field: SentimentPercentileField): string {
  if (!point) return "--";
  if (field === "zt_count") return formatMetricValue(point.ztCount, "家");
  const v = field === "broken_rate" ? point.brokenRate : point.promo1to2;
  return v == null ? "--" : `${(v * 100).toFixed(2)}%`;
}

function MetricRowView({ row, metric, metricsPending, trends }: {
  row: Extract<SentimentRow, { kind: "metric" }>;
  metric: MetricLatest | undefined;
  metricsPending: boolean;
  trends?: SentimentTrends | null;
}) {
  const value = metric?.value ?? null;
  const metaLine = [
    metric?.asOf ? `数据截至 ${formatCnDate(metric.asOf)}` : "无口径日",
    metric?.freq ? FREQ_LABEL[metric.freq] ?? metric.freq : null,
    metric?.caliberVersion ? `口径 ${metric.caliberVersion}` : null,
  ].filter(Boolean).join(" · ");

  return (
    <>
      <tr className="sent-row" data-testid={`sentiment-metric-${row.metricKey}`}>
        <td className="sent-cell-label">{metric?.name ?? row.label}</td>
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
}

function PercentileRowView({ row, trends }: { row: SentimentPercentileRow; trends?: SentimentTrends | null }) {
  const series = trends?.series ?? [];
  const last = series.length > 0 ? series[series.length - 1] : null;
  return (
    <tr className="sent-row" data-testid={`sentiment-percentile-row-${row.field}`}>
      <td className="sent-cell-label">{row.label}<span className="sent-tag">仅分位</span></td>
      <td className="sent-cell-value num">
        <span className="sent-value num">{pointValue(last, row.field)}</span>
        {last ? <span className="sent-missing">{last.tradeDate}</span> : null}
        <PercentileChip field={row.field} trends={trends} />
      </td>
      <td className="sent-cell-meta num"><span>{row.note}</span></td>
    </tr>
  );
}

export interface SentimentModulePanelProps {
  module: SentimentModule;
  metrics: Map<string, MetricLatest>;
  metricsPending?: boolean;
  trends?: SentimentTrends | null;
}

export function SentimentModulePanel({ module, metrics, metricsPending = false, trends }: SentimentModulePanelProps) {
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
              <th scope="col">指标</th>
              <th scope="col" className="sent-th--num">数值</th>
              <th scope="col">窗口 / 新鲜度</th>
            </tr>
          </thead>
          <tbody>
            {tableRows.map((row) =>
              row.kind === "metric"
                ? <MetricRowView key={row.metricKey} row={row} metric={metrics.get(row.metricKey)} metricsPending={metricsPending} trends={trends} />
                : <PercentileRowView key={row.field} row={row} trends={trends} />,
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
}
