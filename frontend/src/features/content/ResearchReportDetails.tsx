import { Tag } from "antd";
import type { ContentItem, ContentMetric } from "@/shared/api/content";
import { ChangeText, NumberText } from "@/shared/ui";
import { resolveRatingChange } from "./newsMeta";

const REASON_LABEL: Record<string, string> = {
  superseded: "重复（已被更新的同评级报告取代）",
  no_quantitative: "无量化字段（评级 / 目标价 / EPS / PE）",
  no_quantitative_field: "无量化字段（评级 / 目标价 / EPS / PE）",
  industry_mismatch: "行业不相关",
  human_rejected: "人工已否决",
};

const DASH = <span className="nw-muted">—</span>;
const textOf = (v: unknown) => (typeof v === "string" && v.trim() !== "" ? v : null);
const metricOf = (item: ContentItem, key: string) => item.metrics.find((m) => m.metric_key === key);
const forecastRows = (item: ContentItem, key: string) =>
  item.metrics.filter((m) => m.metric_key === key && m.period).sort((a, b) => (a.period ?? "").localeCompare(b.period ?? ""));

function ReportMetric({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="nw-metric">
      <span className="nw-metric__label">{label}</span>
      <span className="nw-metric__val">{children}</span>
    </div>
  );
}

function ForecastList({ rows, suffix }: { rows: ContentMetric[]; suffix?: string }) {
  if (rows.length === 0) return DASH;
  return (
    <span style={{ display: "inline-flex", flexWrap: "wrap", gap: "4px 10px" }}>
      {rows.map((m) => (
        <span key={`${m.period}-${m.value}`} style={{ display: "inline-flex", gap: 4 }}>
          <span className="nw-muted">{m.period}</span>
          <NumberText value={m.value} />
          {suffix && <span>{suffix}</span>}
        </span>
      ))}
    </span>
  );
}

export function ResearchReportDetails({ item }: { item: ContentItem }) {
  const rating = metricOf(item, "rating");
  const rc = resolveRatingChange(item);
  const targetPrice = metricOf(item, "target_price");
  const industry = textOf(item.extracted?.industry);
  const coreView = textOf(item.extracted?.core_view);
  const reasons = item.effective === false ? item.ineffective_reasons : [];
  const rcClass = rc?.tone === "up" ? "nw-up" : rc?.tone === "down" ? "nw-down" : rc?.tone === "accent" ? "nw-accent" : "nw-muted";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      {reasons.length > 0 && (
        <div data-testid="research-ineffective-reasons" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6, fontSize: 12 }}>
          <Tag color="warning" bordered={false} style={{ marginInlineEnd: 0 }}>被过滤</Tag>
          <span className="nw-muted">{reasons.map((code) => REASON_LABEL[code] ?? code).join("；")}</span>
        </div>
      )}
      <div className="nw-metrics-strip">
        <ReportMetric label="评级">{rating?.value_text || DASH}</ReportMetric>
        <ReportMetric label="变动">{rc ? <span className={rcClass}>{rc.text}</span> : DASH}</ReportMetric>
        <ReportMetric label="目标价">
          {targetPrice?.value != null ? (
            <span style={{ display: "inline-flex", alignItems: "baseline", gap: 6 }}>
              <span><NumberText value={targetPrice.value} /> 元</span>
              {item.target_upside_pct != null && (
                <span style={{ fontSize: 11.5 }}>(<ChangeText value={item.target_upside_pct} />)</span>
              )}
            </span>
          ) : DASH}
        </ReportMetric>
        {industry && <ReportMetric label="行业">{industry}</ReportMetric>}
        <ReportMetric label="EPS"><ForecastList rows={forecastRows(item, "eps_forecast")} /></ReportMetric>
        <ReportMetric label="PE"><ForecastList rows={forecastRows(item, "pe_forecast")} suffix="x" /></ReportMetric>
      </div>
      {coreView ? (
        <p style={{ margin: 0, fontSize: 12.5, lineHeight: 1.55, color: "var(--text-primary)" }}>{coreView}</p>
      ) : textOf(item.extracted?.core_view_status) === "not_extracted" ? (
        <span className="nw-muted" data-testid="research-core-view-missing" style={{ fontSize: 11.5 }}>
          核心观点未抽取（当前展示结构化量化字段 · AI 观点抽取模块已预留）
        </span>
      ) : null}
    </div>
  );
}
