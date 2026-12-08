import { Tag } from "antd";
import type { ContentItem, ContentMetric } from "@/shared/api/content";
import { NumberText } from "@/shared/ui";

const REASON_LABEL: Record<string, string> = {
  superseded: "重复（已被更新的同评级报告取代）",
  no_quantitative: "无量化字段（评级 / 目标价 / EPS / PE）",
  industry_mismatch: "行业不相关",
  human_rejected: "人工已否决",
};

const DASH = <span className="content-list__metric-num">—</span>;
const textOf = (v: unknown) => (typeof v === "string" && v.trim() !== "" ? v : null);
const metricOf = (item: ContentItem, key: string) => item.metrics.find((m) => m.metric_key === key);
const forecastRows = (item: ContentItem, key: string) =>
  item.metrics.filter((m) => m.metric_key === key && m.period).sort((a, b) => (a.period ?? "").localeCompare(b.period ?? ""));

function ReportMetric({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="content-list__metric">
      <dt className="content-list__metric-label">{label}</dt>
      <dd className="content-list__metric-value">{children}</dd>
    </div>
  );
}

function ForecastList({ rows, suffix }: { rows: ContentMetric[]; suffix?: string }) {
  if (rows.length === 0) return DASH;
  return (
    <>
      {rows.map((m) => (
        <span className="content-list__forecast" key={`${m.period}-${m.value}`}>
          <span className="content-list__metric-period">{m.period}</span>
          <NumberText value={m.value} />
          {suffix && <span>{suffix}</span>}
        </span>
      ))}
    </>
  );
}

export function ResearchReportDetails({ item }: { item: ContentItem }) {
  const rating = metricOf(item, "rating");
  const ratingChange = metricOf(item, "rating_change");
  const targetPrice = metricOf(item, "target_price");
  const industry = textOf(item.extracted?.industry);
  const coreView = textOf(item.extracted?.core_view);
  const reasons = item.effective === false ? item.ineffective_reasons : [];

  return (
    <>
      {reasons.length > 0 && (
        <p className="content-list__report-reasons" data-testid="research-ineffective-reasons">
          <Tag color="warning" bordered={false}>被过滤</Tag>
          {reasons.map((code) => REASON_LABEL[code] ?? code).join("；")}
        </p>
      )}
      <dl className="content-list__metrics content-list__metrics--report">
        <ReportMetric label="评级">{rating?.value_text || DASH}</ReportMetric>
        <ReportMetric label="评级变动">
          {ratingChange?.value_text ? ratingChange.value_text
            : ratingChange?.value != null ? <span className="num" title="东财 ratingChange 数值码">{ratingChange.value}</span>
            : DASH}
        </ReportMetric>
        <ReportMetric label="目标价">
          {targetPrice?.value != null ? <><NumberText value={targetPrice.value} /> <span>元</span></> : DASH}
        </ReportMetric>
        {industry && <ReportMetric label="行业">{industry}</ReportMetric>}
      </dl>
      <dl className="content-list__metrics content-list__metrics--report">
        <ReportMetric label="EPS 预测"><ForecastList rows={forecastRows(item, "eps_forecast")} /></ReportMetric>
        <ReportMetric label="PE 预测"><ForecastList rows={forecastRows(item, "pe_forecast")} suffix="倍" /></ReportMetric>
      </dl>
      {coreView ? (
        <p className="content-list__core-view">{coreView}</p>
      ) : textOf(item.extracted?.core_view_status) === "not_extracted" ? (
        <p className="content-list__missing" data-testid="research-core-view-missing">
          核心观点未抽取（Plan 2 只落结构化元数据）
        </p>
      ) : null}
    </>
  );
}
