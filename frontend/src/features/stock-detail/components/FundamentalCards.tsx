import { Alert, Button, Card, Col, Row, Statistic, Tooltip, Typography } from "antd";
import { InfoCircleOutlined } from "@ant-design/icons";
import { useState } from "react";
import { BlockBoundary, ChangeText, NumberText } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { StockRecord } from "@/shared/types";
import type { FinancialSummary } from "@/shared/api/financial";
import { QualityTag } from "./QualityTag";

interface Props {
  stock: StockRecord;
  summary?: FinancialSummary;
  summaryLoading?: boolean;
  summaryError?: boolean;
  onRetrySummary?: () => void | Promise<unknown>;
}

const VALUATION_METRICS: { label: string; key: keyof StockRecord; type: "cap" | "number" | "percent"; tip?: string }[] = [
  { label: "总市值", key: "marketCap", type: "cap", tip: "总股本 × 最新收盘价" },
  { label: "流通市值", key: "circulatingCap", type: "cap", tip: "流通股本 × 最新收盘价" },
  { label: "PE(TTM)", key: "pe", type: "number", tip: "市盈率（滚动12个月）" },
  { label: "PB", key: "pb", type: "number", tip: "市净率 = 总市值 / 净资产" },
];

const GROWTH_METRICS: { key: "roe" | "revenue_yoy" | "profit_yoy"; label: string; tip?: string; signed: boolean }[] = [
  { key: "roe", label: "ROE", tip: "净资产收益率（最新报告期，未年化）", signed: false },
  { key: "revenue_yoy", label: "营收同比", tip: "最近报告期营收同比增长", signed: true },
  { key: "profit_yoy", label: "净利润同比", tip: "最近报告期净利润同比增长", signed: true },
];

const VALUATION_CARD_MIN_HEIGHT = 208;
const GROWTH_CARD_MIN_HEIGHT = 152;

const MetricLabel = ({ label, tip }: { label: string; tip?: string }) => (
  <span>
    {label}
    {tip && <Tooltip title={tip}><InfoCircleOutlined style={{ marginLeft: 4, color: "#999", fontSize: 12 }} /></Tooltip>}
  </span>
);

function GrowthValue({ value, signed }: { value?: number | null; signed: boolean }) {
  const { colors } = useTheme();
  if (value == null || Number.isNaN(value)) return <span className="num" style={{ color: colors.flat }}>--</span>;
  return signed ? <ChangeText value={value} /> : <span className="num" style={{ color: colors.textPrimary }}>{value.toFixed(2)}%</span>;
}

function GrowthCard({ summary, loading, error, onRetry }: {
  summary?: FinancialSummary; loading: boolean; error: boolean; onRetry?: () => void | Promise<unknown>;
}) {
  const { colors } = useTheme();
  const [retrying, setRetrying] = useState(false);

  const handleRetry = async () => {
    if (!onRetry) return;
    setRetrying(true);
    try { await onRetry(); } finally { setRetrying(false); }
  };

  const growth = GROWTH_METRICS.map((def) => {
    const metric = summary?.metrics?.[def.key];
    const value = metric?.value;
    return { def, metric, value, hasValue: value != null && !Number.isNaN(value) };
  });
  const anyValue = growth.some((g) => g.hasValue);
  const failed = error || retrying;
  const empty = !failed && !loading && !anyValue;

  return (
    <Card
      title="成长与盈利"
      size="small"
      data-testid="growth-card"
      style={{ minHeight: GROWTH_CARD_MIN_HEIGHT }}
      extra={summary?.latest_period && anyValue ? <span style={{ fontSize: 12, color: colors.textSecondary }}>报告期 {summary.latest_period}</span> : undefined}
    >
      {failed ? (
        <Alert
          type="error"
          showIcon
          data-testid="growth-card-error"
          message="加载失败 · 不代表没有财报数据"
          action={<Button size="small" loading={retrying} disabled={retrying} data-testid="growth-card-retry" onClick={() => void handleRetry()}>重试</Button>}
        />
      ) : (
        <>
          {empty && <Typography.Text type="secondary" style={{ fontSize: 12, display: "block", marginBottom: 8 }} data-testid="growth-card-empty">暂无财报数据</Typography.Text>}
          <Row gutter={[16, 16]}>
            {growth.map(({ def, metric, value, hasValue }) => (
              <Col key={def.key} xs={12} sm={8}>
                <Statistic title={<MetricLabel label={def.label} tip={def.tip} />} valueRender={() => <GrowthValue value={value} signed={def.signed} />} />
                {hasValue && <div style={{ marginTop: 2 }}><QualityTag quality={metric?.quality} source={metric?.source} /></div>}
              </Col>
            ))}
          </Row>
        </>
      )}
    </Card>
  );
}

export function FundamentalCards({ stock, summary, summaryLoading = false, summaryError = false, onRetrySummary }: Props) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <BlockBoundary title="估值指标" minHeight={VALUATION_CARD_MIN_HEIGHT}>
        <Card title="估值指标" size="small" data-testid="valuation-card">
          <Row gutter={[16, 16]}>
            {VALUATION_METRICS.map((m) => {
              const val = stock[m.key] as number | undefined;
              return (
                <Col key={m.key} xs={12} sm={6} lg={12}>
                  <Statistic
                    title={<MetricLabel label={m.label} tip={m.tip} />}
                    valueRender={() => m.type === "cap" ? <NumberText value={val} unit="cap" /> : m.type === "percent" ? <ChangeText value={val} /> : <NumberText value={val} />}
                  />
                </Col>
              );
            })}
          </Row>
        </Card>
      </BlockBoundary>
      <BlockBoundary title="成长与盈利" minHeight={GROWTH_CARD_MIN_HEIGHT}>
        <GrowthCard summary={summary} loading={summaryLoading} error={summaryError} onRetry={onRetrySummary} />
      </BlockBoundary>
    </div>
  );
}
