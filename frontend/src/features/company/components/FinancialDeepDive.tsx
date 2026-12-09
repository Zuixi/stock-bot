import { useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Button,
  Card,
  Col,
  Empty,
  Modal,
  Row,
  Segmented,
  Space,
  Spin,
  Statistic,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { fetchFinancialMetricsHistory, type MetricHistory } from "@/shared/api/financial";
import {
  fetchCompanyStatements,
  fetchReportRevisions,
  type CompanyAnalysis,
  type DupontPoint,
  type ReportRevisionItem,
  type StatementBasis,
  type StatementRow,
} from "@/shared/api/company";
import type { Exchange } from "@/shared/types";
import { EChart } from "@/shared/ui/EChart";
import { fmtFixed, fmtRatioX, fmtSigned, fmtYi, formatCnDate } from "@/shared/ui";
import { useFinancialSummary } from "@/features/stock-detail/hooks/useFinancialSummary";
import { QualityTag } from "@/features/stock-detail/components/QualityTag";
import { alignMetricSeries } from "@/features/stock-detail/lib/metricSeries";

const SUMMARY_METRICS = [
  { key: "roe", label: "ROE", tip: "净资产收益率" },
  { key: "gross_margin", label: "毛利率", tip: "销售毛利率" },
  { key: "net_margin", label: "净利率", tip: "销售净利率" },
  { key: "debt_to_asset", label: "资产负债率", tip: "总负债 / 总资产" },
  { key: "current_ratio", label: "流动比率", tip: "流动资产 / 流动负债" },
  { key: "ocf_to_net_profit", label: "经营现金流/净利润", tip: "经营性现金流净额 / 净利润" },
  { key: "revenue_yoy", label: "营收同比", tip: "营业收入同比增长" },
  { key: "profit_yoy", label: "净利润同比", tip: "净利润同比增长" },
];

const MARGIN_KEYS = ["roe", "gross_margin", "net_margin", "debt_to_asset"];
const GROWTH_KEYS = ["revenue_yoy", "profit_yoy"];
const METRIC_LABELS = Object.fromEntries(SUMMARY_METRICS.map((m) => [m.key, m.label]));

const BASIS_OPTIONS: { label: string; value: StatementBasis }[] = [
  { label: "单季(Q)", value: "q" },
  { label: "TTM", value: "ttm" },
  { label: "年度(FY)", value: "fy" },
  { label: "累计(YTD)", value: "ytd" },
];

const STMT_TYPE_OPTIONS = [
  { label: "利润表", value: "income" },
  { label: "资产负债表", value: "balance" },
  { label: "现金流量表", value: "cashflow" },
];

const VIEW_MODE_OPTIONS = [
  { label: "金额(亿)", value: "amt" },
  { label: "环比/同比变动%", value: "chg" },
  { label: "共同比%", value: "common" },
];

function SeparatedTrendChart({
  title,
  histories,
  keys,
}: {
  title: string;
  histories: MetricHistory[];
  keys: string[];
}) {
  const subset = useMemo(
    () => histories.filter((h) => keys.includes(h.metric_key)),
    [histories, keys]
  );
  const option = useMemo(() => {
    const { periods, series } = alignMetricSeries(subset);
    return {
      tooltip: { trigger: "axis" as const },
      legend: { data: series.map((s) => METRIC_LABELS[s.name] ?? s.name) },
      grid: { left: 54, right: 16, top: 36, bottom: 32 },
      xAxis: { type: "category" as const, data: periods },
      yAxis: { type: "value" as const, scale: true, axisLabel: { formatter: "{value}%" } },
      series: series.map((s) => ({
        name: METRIC_LABELS[s.name] ?? s.name,
        type: "line" as const,
        smooth: false,
        connectNulls: false,
        showSymbol: false,
        data: s.values,
      })),
    };
  }, [subset]);

  return (
    <Card size="small" title={title}>
      {subset.length ? <EChart option={option} height={240} /> : <Empty description="暂无历史趋势数据" />}
    </Card>
  );
}

interface Props {
  exchange: Exchange;
  symbol: string;
  analysis?: CompanyAnalysis;
}

export function FinancialDeepDive({ exchange, symbol, analysis }: Props) {
  const [basis, setBasis] = useState<StatementBasis>("q");
  const [stmtType, setStmtType] = useState<"income" | "balance" | "cashflow">("income");
  const [viewMode, setViewMode] = useState<"amt" | "chg" | "common">("amt");
  const [revisionPeriod, setRevisionPeriod] = useState<string | null>(null);

  const summaryQuery = useFinancialSummary(exchange, symbol);
  const historyQuery = useQuery({
    queryKey: ["financial-metrics-history", exchange, symbol],
    queryFn: () => fetchFinancialMetricsHistory(exchange, symbol, [...MARGIN_KEYS, ...GROWTH_KEYS]),
    enabled: Boolean(exchange && symbol),
  });
  const matrixQuery = useQuery({
    queryKey: ["company-statements", symbol, basis],
    queryFn: () => fetchCompanyStatements(symbol, basis, 8),
    enabled: Boolean(symbol),
    placeholderData: keepPreviousData,
  });
  const revisionQuery = useQuery({
    queryKey: ["report-revisions", exchange, symbol, revisionPeriod],
    queryFn: () => fetchReportRevisions(exchange, symbol, revisionPeriod ?? ""),
    enabled: Boolean(revisionPeriod),
  });

  const eq = analysis?.earnings_quality;
  const dupont = analysis?.dupont ?? [];
  const histories = historyQuery.data ?? [];
  const matrix = matrixQuery.data;

  const activeRows: StatementRow[] = useMemo(() => {
    if (!matrix) return [];
    return matrix[stmtType] ?? [];
  }, [matrix, stmtType]);

  const baseValues = useMemo(() => {
    const baseRow = activeRows.find((r) => r.is_common_base) ?? activeRows[0];
    return baseRow?.values ?? [];
  }, [activeRows]);

  const tableColumns: ColumnsType<Record<string, unknown>> = useMemo(() => {
    const periods = matrix?.periods ?? [];
    return [
      {
        title: "核心科目",
        dataIndex: "label",
        key: "label",
        width: 190,
        fixed: "left",
        render: (text: string, r: Record<string, unknown>) => (
          <span style={{ fontWeight: r.__bold ? 700 : 400 }}>{text}</span>
        ),
      },
      ...periods.map((p, idx) => ({
        title: (
          <Space size={4}>
            <span>{p.label}</span>
            {p.revision_count > 0 && (
              <Tag
                color="warning"
                style={{ cursor: "pointer", marginInlineEnd: 0, fontSize: 10 }}
                onClick={() => setRevisionPeriod(p.period)}
              >
                修订{p.revision_count}
              </Tag>
            )}
          </Space>
        ),
        dataIndex: `c_${idx}`,
        key: `c_${idx}`,
        align: "right" as const,
        width: 112,
        render: (val: string) => <span className="num">{val}</span>,
      })),
    ];
  }, [matrix?.periods]);

  const tableData = useMemo(() => {
    return activeRows.map((row) => {
      const rec: Record<string, unknown> = { key: row.key, label: row.label, __bold: row.is_bold };
      row.values.forEach((v, idx) => {
        if (viewMode === "amt") {
          rec[`c_${idx}`] = row.is_money ? fmtFixed(v, 2) : fmtFixed(v, 3);
        } else if (viewMode === "common") {
          const base = baseValues[idx];
          if (v == null || base == null || base === 0 || !row.is_money) {
            rec[`c_${idx}`] = "--";
          } else {
            rec[`c_${idx}`] = fmtFixed((v / base) * 100, 1, "%");
          }
        } else {
          const prev = idx > 0 ? row.values[idx - 1] : null;
          if (v == null || prev == null || prev === 0) {
            rec[`c_${idx}`] = "--";
          } else {
            rec[`c_${idx}`] = fmtSigned(((v - prev) / Math.abs(prev)) * 100, 1, "%");
          }
        }
      });
      return rec;
    });
  }, [activeRows, viewMode, baseValues]);

  const dupontCols: ColumnsType<DupontPoint> = [
    { title: "报告期", dataIndex: "period", key: "period" },
    { title: "ROE", dataIndex: "roe", align: "right", render: (v: number | null) => <strong className="num">{fmtFixed(v, 2, "%")}</strong> },
    { title: "销售净利率", dataIndex: "net_margin", align: "right", render: (v: number | null) => <span className="num">{fmtFixed(v, 2, "%")}</span> },
    { title: "总资产周转率", dataIndex: "asset_turnover", align: "right", render: (v: number | null) => <span className="num">{fmtRatioX(v, 2)}</span> },
    { title: "权益乘数(杠杆)", dataIndex: "equity_multiplier", align: "right", render: (v: number | null) => <span className="num">{fmtRatioX(v, 2)}</span> },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* 1. 保留「财务摘要」卡片契约，复用 useFinancialSummary 零重复请求 */}
      {summaryQuery.isLoading ? (
        <div style={{ display: "flex", justifyContent: "center", padding: 32 }}><Spin /></div>
      ) : summaryQuery.data && (
        <Card size="small" title="财务摘要">
          <Row gutter={[16, 16]}>
            {SUMMARY_METRICS.map((m) => {
              const metric = summaryQuery.data?.metrics?.[m.key];
              return (
                <Col key={m.key} xs={12} sm={8} lg={6}>
                  <Tooltip title={m.tip}>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>{m.label}</Typography.Text>
                  </Tooltip>
                  <div className="num" style={{ fontSize: 19, fontWeight: 600, marginTop: 4 }}>
                    {fmtFixed(metric?.value, 2, metric?.unit ?? "")}
                  </div>
                  <div style={{ marginTop: 4 }}>
                    <QualityTag quality={metric?.quality} source={metric?.source} />
                  </div>
                </Col>
              );
            })}
          </Row>
        </Card>
      )}

      {/* 2. 杜邦拆解 + 盈利含金量 */}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card size="small" title="杜邦拆解（ROE = 净利率 × 周转率 × 权益乘数）">
            {dupont.length ? (
              <Table<DupontPoint>
                size="small"
                rowKey="period"
                pagination={false}
                columns={dupontCols}
                dataSource={dupont}
              />
            ) : (
              <Empty description="暂无杜邦拆解数据" />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card
            size="small"
            title="盈利含金量与自由现金流（TTM）"
            extra={eq?.period ? <Typography.Text type="secondary" style={{ fontSize: 12 }}>截至 {formatCnDate(eq.period)}</Typography.Text> : null}
          >
            <Row gutter={[12, 12]}>
              <Col span={8}>
                <Statistic title="净现比 (OCF/NP)" value={fmtRatioX(eq?.ocf_to_net_profit, 2)} valueStyle={{ fontSize: 18 }} />
              </Col>
              <Col span={8}>
                <Statistic title="收现比 (收现/营收)" value={fmtRatioX(eq?.cash_to_revenue, 2)} valueStyle={{ fontSize: 18 }} />
              </Col>
              <Col span={8}>
                <Statistic title="扣非/归母占比" value={fmtFixed(eq?.deduct_to_net_profit, 1, "%")} valueStyle={{ fontSize: 18 }} />
              </Col>
              <Col span={8}>
                <Statistic title="经营现金流 (TTM)" value={fmtYi(eq?.ocf_yi, 2)} valueStyle={{ fontSize: 16 }} />
              </Col>
              <Col span={8}>
                <Statistic title="近似自由现金流" value={fmtYi(eq?.approx_fcf_yi, 2)} valueStyle={{ fontSize: 16 }} />
              </Col>
              <Col span={8}>
                <Statistic title="扣非归母净利" value={fmtYi(eq?.deduct_n_income_yi, 2)} valueStyle={{ fontSize: 16 }} />
              </Col>
            </Row>
          </Card>
        </Col>
      </Row>

      {/* 3. 分轴趋势图（不再把增速与利润率混画在一张图上） */}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <SeparatedTrendChart title="盈利与杠杆率趋势（%）" histories={histories} keys={MARGIN_KEYS} />
        </Col>
        <Col xs={24} lg={12}>
          <SeparatedTrendChart title="营收与净利润同比趋势（%）" histories={histories} keys={GROWTH_KEYS} />
        </Col>
      </Row>

      {/* 4. 机构级三表矩阵（单季/TTM/年度/累计 × 金额/变动%/共同比%） */}
      <Card
        size="small"
        title="机构级财务报表（金额单位：亿元）"
        extra={
          <Space wrap size={8}>
            <Segmented
              size="small"
              options={STMT_TYPE_OPTIONS}
              value={stmtType}
              onChange={(v) => setStmtType(v as "income" | "balance" | "cashflow")}
            />
            <Segmented
              size="small"
              options={BASIS_OPTIONS}
              value={basis}
              onChange={(v) => setBasis(v as StatementBasis)}
            />
            <Segmented
              size="small"
              options={VIEW_MODE_OPTIONS}
              value={viewMode}
              onChange={(v) => setViewMode(v as "amt" | "chg" | "common")}
            />
          </Space>
        }
      >
        {matrixQuery.isLoading ? (
          <div style={{ display: "flex", justifyContent: "center", padding: 32 }}><Spin /></div>
        ) : activeRows.length ? (
          <Table
            size="small"
            pagination={false}
            columns={tableColumns}
            dataSource={tableData}
            scroll={{ x: "max-content" }}
          />
        ) : (
          <Empty description="暂无该口径财务报表数据" />
        )}
      </Card>

      <Modal
        title={`财报修订记录 · ${revisionPeriod ?? ""}`}
        open={Boolean(revisionPeriod)}
        onCancel={() => setRevisionPeriod(null)}
        footer={[
          <Button key="close" onClick={() => setRevisionPeriod(null)}>
            关闭
          </Button>,
        ]}
        width={620}
      >
        <Table<ReportRevisionItem>
          size="small"
          rowKey="id"
          loading={revisionQuery.isLoading}
          pagination={false}
          dataSource={revisionQuery.data ?? []}
          columns={[
            { title: "报告期", dataIndex: "end_date", render: (v: string) => formatCnDate(v) },
            { title: "类型", dataIndex: "report_type" },
            { title: "公告日", dataIndex: "ann_date", render: (v: string | null) => (v ? formatCnDate(v) : "--") },
            { title: "质量状态", dataIndex: "quality_status" },
            { title: "修订标志", dataIndex: "update_flag", render: (v: string | null) => v ?? "--" },
          ]}
        />
      </Modal>
    </div>
  );
}
