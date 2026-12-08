import { Alert, Card, Col, Empty, Row, Segmented, Spin, Table, Tooltip, Typography } from "antd";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchFinancialMetricsHistory, fetchFinancialStatements, type MetricHistory } from "@/shared/api/financial";
import type { Exchange } from "@/shared/types";
import { EChart } from "@/shared/ui/EChart";
import { QualityTag } from "./QualityTag";
import { useFinancialSummary } from "../hooks/useFinancialSummary";
import { alignMetricSeries } from "../lib/metricSeries";

const PERIOD_COUNTS = [4, 8, 12, 20].map((value) => ({ label: `${value}期`, value }));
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
const CHART_METRIC_KEYS = ["roe", "gross_margin", "net_margin", "debt_to_asset", "revenue_yoy", "profit_yoy"];
const METRIC_LABELS = Object.fromEntries(SUMMARY_METRICS.map((m) => [m.key, m.label]));

type StatementField = [key: string, label: string, money?: boolean];
const INCOME_FIELDS: StatementField[] = [
  ["revenue", "营业收入", true], ["operate_cost", "营业成本", true], ["operate_profit", "营业利润", true],
  ["total_profit", "利润总额", true], ["n_income", "净利润", true], ["n_income_attr_p", "归母净利润", true],
  ["deduct_n_income", "扣非净利润", true], ["sell_exp", "销售费用", true], ["admin_exp", "管理费用", true],
  ["fin_exp", "财务费用", true], ["rd_exp", "研发费用", true], ["basic_eps", "基本每股收益(元)"], ["diluted_eps", "稀释每股收益(元)"],
];
const BALANCE_FIELDS: StatementField[] = [
  ["total_assets", "总资产", true], ["total_liab", "总负债", true], ["total_hldr_eqy_exc_min_int", "归母净资产", true],
  ["total_hldr_eqy_inc_min_int", "净资产(含少数股东)", true], ["money_cap", "货币资金", true], ["accounts_receiv", "应收账款", true],
  ["inventories", "存货", true], ["fix_assets", "固定资产", true], ["intan_assets", "无形资产", true],
  ["st_borrow", "短期借款", true], ["lt_borrow", "长期借款", true],
];
const CASH_FLOW_FIELDS: StatementField[] = [
  ["n_cashflow_act", "经营活动现金流净额", true], ["n_cashflow_inv_act", "投资活动现金流净额", true],
  ["n_cashflow_fin_act", "筹资活动现金流净额", true], ["c_cash_equ_end_period", "期末现金及等价物", true],
];

const formatValue = (v: number | null | undefined, unit?: string | null) =>
  v == null || Number.isNaN(v) ? "--" : `${v.toLocaleString("zh-CN", { maximumFractionDigits: Math.abs(v) >= 100 ? 1 : 2 })}${unit ?? ""}`;
const formatYi = (v: number | null | undefined) => (v == null || Number.isNaN(v) ? "--" : `${(v / 1e8).toFixed(2)}亿`);
const CenteredSpin = () => <div style={{ display: "flex", justifyContent: "center", padding: 40 }}><Spin /></div>;

function MetricsHistoryChart({ histories }: { histories: MetricHistory[] }) {
  const option = useMemo(() => {
    const { periods, series } = alignMetricSeries(histories);
    return {
      tooltip: { trigger: "axis" as const },
      legend: { data: series.map((s) => METRIC_LABELS[s.name] ?? s.name) },
      grid: { left: 60, right: 20, top: 40, bottom: 40 },
      xAxis: { type: "category" as const, data: periods },
      yAxis: { type: "value" as const, scale: true },
      series: series.map((s) => ({ name: METRIC_LABELS[s.name] ?? s.name, type: "line" as const, smooth: false, connectNulls: false, showSymbol: false, data: s.values })),
    };
  }, [histories]);
  return <EChart option={option} height={320} />;
}

function StatementsCard({ title, rows, periods, fields }: {
  title: string; rows: Record<string, unknown>[]; periods: string[]; fields: StatementField[];
}) {
  const byPeriod = new Map(rows.map((r) => [String(r["period"]), r]));
  const columns = [
    { title: "科目", dataIndex: "label", key: "label", width: 180, fixed: "left" as const },
    ...periods.map((p) => ({ title: p, key: p, dataIndex: p, align: "right" as const, width: 110 })),
  ];
  const data = fields.map(([key, label, money]) => {
    const row: Record<string, string> = { key: label, label };
    for (const p of periods) {
      const raw = byPeriod.get(p)?.[key] as number | null | undefined;
      row[p] = money ? formatYi(raw) : formatValue(raw);
    }
    return row;
  });

  return (
    <Card size="small" title={title} extra={<Typography.Text type="secondary" style={{ fontSize: 12 }}>金额单位：亿元</Typography.Text>}>
      {rows.length && periods.length
        ? <Table size="small" columns={columns} dataSource={data} pagination={false} scroll={{ x: "max-content" }} />
        : <Empty description="暂无数据" />}
    </Card>
  );
}

export function FinancialTab({ exchange, symbol }: { exchange: Exchange; symbol: string }) {
  const [periodCount, setPeriodCount] = useState(8);
  const summaryQuery = useFinancialSummary(exchange, symbol);
  const historyQuery = useQuery({
    queryKey: ["financial-metrics-history", exchange, symbol],
    queryFn: () => fetchFinancialMetricsHistory(exchange, symbol, CHART_METRIC_KEYS),
    enabled: Boolean(exchange && symbol),
  });
  const statementsQuery = useQuery({
    queryKey: ["financial-statements", exchange, symbol, periodCount],
    queryFn: () => fetchFinancialStatements(exchange, symbol, periodCount),
    enabled: Boolean(exchange && symbol),
  });

  const histories = historyQuery.data ?? [];
  const statements = statementsQuery.data;
  const periods = useMemo(() => statements?.periods?.map((p) => p.period) ?? [], [statements]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {summaryQuery.isLoading ? <CenteredSpin /> : summaryQuery.data && (
        <Card size="small" title="财务摘要">
          <Row gutter={[16, 16]}>
            {SUMMARY_METRICS.map((m) => {
              const metric = summaryQuery.data?.metrics?.[m.key];
              return (
                <Col key={m.key} xs={12} sm={8} lg={6}>
                  <Tooltip title={m.tip}><Typography.Text type="secondary" style={{ fontSize: 12 }}>{m.label}</Typography.Text></Tooltip>
                  <div style={{ fontSize: 20, fontWeight: 600, marginTop: 4 }}>{formatValue(metric?.value, metric?.unit)}</div>
                  <div style={{ marginTop: 4 }}><QualityTag quality={metric?.quality} source={metric?.source} /></div>
                </Col>
              );
            })}
          </Row>
        </Card>
      )}

      <Card
        size="small"
        title="财务指标趋势"
        extra={<Segmented size="small" options={PERIOD_COUNTS} value={periodCount} onChange={(v) => setPeriodCount(v as number)} />}
      >
        {historyQuery.isLoading ? <CenteredSpin /> : histories.length ? <MetricsHistoryChart histories={histories} /> : <Empty description="暂无财务指标历史数据" />}
      </Card>

      <Card size="small" title="财务报告">
        {statementsQuery.isLoading ? <CenteredSpin /> : !statements ? <Empty description="暂无财务报告数据" /> : (
          <>
            <Alert type="info" showIcon style={{ marginBottom: 12 }} message={`报告期共 ${periods.length} 期 · 金额单位为人民币亿元`} />
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <StatementsCard title="利润表" rows={statements.income_statement as unknown as Record<string, unknown>[]} periods={periods} fields={INCOME_FIELDS} />
              <StatementsCard title="资产负债表" rows={statements.balance_sheet as unknown as Record<string, unknown>[]} periods={periods} fields={BALANCE_FIELDS} />
              <StatementsCard title="现金流量表" rows={statements.cash_flow as unknown as Record<string, unknown>[]} periods={periods} fields={CASH_FLOW_FIELDS} />
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
