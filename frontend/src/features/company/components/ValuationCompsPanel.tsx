import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Row,
  Segmented,
  Slider,
  Space,
  Spin,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { InfoCircleOutlined } from "@ant-design/icons";
import {
  fetchValuationHistory,
  type ValuationMetric,
  type ValuationRange,
} from "@/shared/api/financial";
import type { CompanyAnalysis, PeerMetricItem } from "@/shared/api/company";
import type { Exchange, StockRecord } from "@/shared/types";
import { EChart } from "@/shared/ui/EChart";
import { fmtFixed, fmtMultiple, fmtSigned, fmtYi, formatCnDate } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { StockRangeStats } from "@/features/stock-detail/hooks/useStockRangeStats";
import "../company.css";

const METRICS: { label: string; value: ValuationMetric }[] = [
  { label: "PE(TTM)", value: "pe_ttm" },
  { label: "PE", value: "pe" },
  { label: "PB", value: "pb" },
  { label: "PS(TTM)", value: "ps_ttm" },
  { label: "PS", value: "ps" },
  { label: "股息率", value: "dividend_yield" },
];
const METRIC_LABELS = Object.fromEntries(METRICS.map((m) => [m.value, m.label]));
const RANGES: { label: string; value: ValuationRange }[] = [
  { label: "1年", value: "1y" },
  { label: "3年", value: "3y" },
  { label: "5年", value: "5y" },
];
const RANGE_LABELS = Object.fromEntries(RANGES.map((r) => [r.value, r.label]));

const useValuation = (
  exchange: Exchange,
  symbol: string,
  metric: ValuationMetric,
  range: ValuationRange
) =>
  useQuery({
    queryKey: ["valuation-history", exchange, symbol, metric, range],
    queryFn: () => fetchValuationHistory(exchange, symbol, metric, range),
    enabled: Boolean(exchange && symbol),
    placeholderData: keepPreviousData,
  });

function quantile(sorted: number[], q: number): number | null {
  if (!sorted.length) return null;
  const idx = (sorted.length - 1) * q;
  const lo = Math.floor(idx);
  const hi = Math.ceil(idx);
  if (lo === hi) return sorted[lo];
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (idx - lo);
}

interface Props {
  exchange: Exchange;
  symbol: string;
  stock: StockRecord;
  analysis?: CompanyAnalysis;
  rangeStats?: StockRangeStats | null;
}

export function ValuationCompsPanel({ exchange, symbol, stock, analysis, rangeStats }: Props) {
  const navigate = useNavigate();
  const { colors } = useTheme();
  const [metric, setMetric] = useState<ValuationMetric>("pe_ttm");
  const [range, setRange] = useState<ValuationRange>("3y");
  const [excludedPeers, setExcludedPeers] = useState<string[]>([]);
  const [growthMid, setGrowthMid] = useState<number>(15);
  const [peMid, setPeMid] = useState<number | null>(null);

  const mainQuery = useValuation(exchange, symbol, metric, range);
  const peQuery = useValuation(exchange, symbol, "pe_ttm", "3y");
  const pbQuery = useValuation(exchange, symbol, "pb", "3y");
  const dyQuery = useValuation(exchange, symbol, "dividend_yield", "3y");

  const data = mainQuery.data;
  const periods = useMemo(() => data?.series.map((s) => s.trade_date) ?? [], [data]);
  const series = useMemo(() => data?.series.map((s) => s.value) ?? [], [data]);

  const bands = useMemo(() => {
    const valid = series
      .filter((v): v is number => v != null && Number.isFinite(v) && v > 0)
      .sort((a, b) => a - b);
    return {
      p25: quantile(valid, 0.25),
      p50: quantile(valid, 0.5),
      p75: quantile(valid, 0.75),
    };
  }, [series]);

  const bandChartOption = useMemo(() => {
    const markLines: Array<{ yAxis: number; name: string; lineStyle: { color: string; type: string } }> = [];
    if (bands.p75 != null) markLines.push({ yAxis: bands.p75, name: "P75", lineStyle: { color: colors.up, type: "dashed" } });
    if (bands.p50 != null) markLines.push({ yAxis: bands.p50, name: "P50 中位", lineStyle: { color: colors.flat, type: "dashed" } });
    if (bands.p25 != null) markLines.push({ yAxis: bands.p25, name: "P25", lineStyle: { color: colors.down, type: "dashed" } });

    return {
      tooltip: { trigger: "axis" as const },
      grid: { left: 56, right: 48, top: 24, bottom: 36 },
      xAxis: { type: "category" as const, data: periods },
      yAxis: { type: "value" as const, scale: true },
      series: [
        {
          name: METRIC_LABELS[metric] ?? metric,
          type: "line" as const,
          smooth: false,
          connectNulls: false,
          showSymbol: false,
          data: series,
          markLine: markLines.length ? { symbol: "none", silent: true, data: markLines } : undefined,
        },
      ],
    };
  }, [periods, series, metric, bands, colors]);

  const currentPct = data?.percentiles?.[range] ?? null;
  const stats = [
    { label: "PE(TTM) 当前值", value: peQuery.data?.current, tip: "最新滚动 12 个月市盈率" },
    { label: "PE(TTM) 3年分位", value: peQuery.data?.percentiles?.["3y"], unit: "%", tip: "当前 PE 处于近 3 年的历史百分位" },
    { label: "PB 3年分位", value: pbQuery.data?.percentiles?.["3y"], unit: "%", tip: "当前 PB 处于近 3 年的历史百分位" },
    { label: "当前股息率", value: dyQuery.data?.current, unit: "%", tip: "按最近分红与股价计算" },
  ];

  // Auto-Comps interactive peer filtering
  const allPeers = useMemo(() => analysis?.peers.peers ?? [], [analysis?.peers.peers]);
  const activePeers = useMemo(
    () => allPeers.filter((p) => p.is_self || !excludedPeers.includes(p.symbol)),
    [allPeers, excludedPeers]
  );
  const peerBench = useMemo(() => {
    const others = activePeers.filter((p) => !p.is_self);
    const selfRow = activePeers.find((p) => p.is_self);
    const med = (vals: Array<number | null>) => {
      const s = vals.filter((v): v is number => v != null && Number.isFinite(v)).sort((a, b) => a - b);
      return quantile(s, 0.5);
    };
    const medPe = med(others.map((p) => (p.pe_ttm && p.pe_ttm > 0 ? p.pe_ttm : null)));
    const medPb = med(others.map((p) => (p.pb && p.pb > 0 ? p.pb : null)));
    const medRoe = med(others.map((p) => p.roe));
    const medGm = med(others.map((p) => p.gross_margin));
    const pePrem =
      selfRow?.pe_ttm && selfRow.pe_ttm > 0 && medPe && medPe > 0
        ? ((selfRow.pe_ttm / medPe) - 1) * 100
        : null;
    return { medPe, medPb, medRoe, medGm, pePrem };
  }, [activePeers]);

  // Football Field bars
  const footballBars = useMemo(() => {
    const price = stock.latestPrice;
    const eps = analysis?.eps_ttm;
    const rows: Array<{ label: string; lo: number; hi: number; color: string }> = [];
    if (rangeStats && rangeStats.low52w > 0 && rangeStats.high52w > rangeStats.low52w) {
      rows.push({ label: "52周价格区间", lo: rangeStats.low52w, hi: rangeStats.high52w, color: colors.flat });
    }
    const peValid = (peQuery.data?.series ?? [])
      .map((s) => s.value)
      .filter((v): v is number => v != null && v > 0)
      .sort((a, b) => a - b);
    const pe25 = quantile(peValid, 0.25);
    const pe75 = quantile(peValid, 0.75);
    if (eps && eps > 0 && pe25 && pe75 && pe75 > pe25) {
      rows.push({ label: "3年PE(P25~P75)", lo: eps * pe25, hi: eps * pe75, color: colors.accent });
    }
    if (eps && eps > 0 && peerBench.medPe && peerBench.medPe > 0) {
      rows.push({
        label: "同行中位PE±15%",
        lo: eps * peerBench.medPe * 0.85,
        hi: eps * peerBench.medPe * 1.15,
        color: colors["regime-cooling"],
      });
    }
    if (!rows.length || !price) return null;
    const allVals = rows.flatMap((r) => [r.lo, r.hi]).concat([price]);
    const min = Math.min(...allVals) * 0.92;
    const max = Math.max(...allVals) * 1.06;
    const span = max - min || 1;
    return { rows, price, pct: (v: number) => Math.max(0, Math.min(100, ((v - min) / span) * 100)) };
  }, [stock.latestPrice, analysis?.eps_ttm, rangeStats, peQuery.data, peerBench.medPe, colors]);

  // PB-ROE Scatter EChart
  const scatterOption = useMemo(() => {
    const pts = activePeers.filter((p) => p.roe != null && p.pb != null && p.pb > 0);
    if (!pts.length) return null;
    return {
      tooltip: {
        trigger: "item" as const,
        formatter: (params: { data?: { name: string; value: [number, number] } }) => {
          const d = params.data;
          if (!d) return "";
          return `${d.name}<br/>ROE: ${fmtFixed(d.value[0], 1, "%")}<br/>PB: ${fmtMultiple(d.value[1], 2)}`;
        },
      },
      grid: { left: 48, right: 24, top: 24, bottom: 38 },
      xAxis: { type: "value" as const, name: "ROE(%)", nameLocation: "middle" as const, nameGap: 24 },
      yAxis: { type: "value" as const, name: "PB(x)", scale: true },
      series: [
        {
          type: "scatter" as const,
          symbolSize: (val: unknown, params: { data?: { isSelf?: boolean } }) => (params.data?.isSelf ? 16 : 10),
          label: { show: true, position: "top" as const, formatter: "{b}", fontSize: 11 },
          data: pts.map((p) => ({
            name: p.name,
            value: [p.roe as number, p.pb as number],
            isSelf: p.is_self,
            itemStyle: { color: p.is_self ? colors.accent : colors.flat },
          })),
        },
      ],
    };
  }, [activePeers, colors]);

  // 3x3 Scenario Sensitivity Matrix
  const effectivePeMid = useMemo(() => {
    if (peMid != null) return peMid;
    const curPe = peQuery.data?.current ?? stock.pe;
    if (curPe && curPe > 4 && curPe < 80) return Math.round(curPe);
    return 18;
  }, [peMid, peQuery.data?.current, stock.pe]);

  const gSteps = [growthMid - 10, growthMid, growthMid + 10];
  const peSteps = [Math.max(4, effectivePeMid - 3), effectivePeMid, effectivePeMid + 3];

  const peerColumns: ColumnsType<PeerMetricItem> = [
    {
      title: "可比公司",
      key: "name",
      fixed: "left",
      width: 155,
      render: (_, r) => (
        <Space size={4}>
          <Typography.Link
            strong={r.is_self}
            onClick={() => {
              if (!r.is_self) navigate(`/company/${r.symbol}`);
            }}
          >
            {r.name}
          </Typography.Link>
          <span className="num" style={{ fontSize: 11, color: colors.textSecondary }}>{r.symbol}</span>
          {r.is_self && <Tag color="blue" style={{ marginInlineEnd: 0, fontSize: 10 }}>本股</Tag>}
        </Space>
      ),
    },
    { title: "市值", dataIndex: "market_cap_yi", align: "right", render: (v: number | null) => <span className="num">{fmtYi(v, 1)}</span> },
    { title: "EV", dataIndex: "ev_yi", align: "right", render: (v: number | null) => <span className="num">{fmtYi(v, 1)}</span> },
    { title: "PE(TTM)", dataIndex: "pe_ttm", align: "right", render: (v: number | null) => <span className="num">{fmtMultiple(v, 1)}</span> },
    { title: "PB", dataIndex: "pb", align: "right", render: (v: number | null) => <span className="num">{fmtMultiple(v, 2)}</span> },
    { title: "ROE", dataIndex: "roe", align: "right", render: (v: number | null) => <span className="num">{fmtFixed(v, 1, "%")}</span> },
    { title: "毛利率", dataIndex: "gross_margin", align: "right", render: (v: number | null) => <span className="num">{fmtFixed(v, 1, "%")}</span> },
    {
      title: "操作",
      key: "act",
      align: "center",
      width: 64,
      render: (_, r) =>
        r.is_self ? (
          "--"
        ) : (
          <Button
            size="small"
            type="text"
            onClick={() => setExcludedPeers((prev) => [...prev, r.symbol])}
          >
            剔除
          </Button>
        ),
    },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* 1. 保留「估值摘要」卡片及完全相同的 query key 契约 */}
      <Card size="small" title="估值摘要">
        <Row gutter={[16, 16]}>
          {stats.map((s) => (
            <Col xs={12} sm={6} key={s.label}>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {s.label}
                <Tooltip title={s.tip}>
                  <InfoCircleOutlined style={{ marginLeft: 4, color: colors.textSecondary, fontSize: 12 }} />
                </Tooltip>
              </Typography.Text>
              <div className="num" style={{ fontSize: 20, fontWeight: 600, marginTop: 4 }}>
                {s.value == null || Number.isNaN(s.value)
                  ? "--"
                  : `${s.value.toLocaleString("zh-CN", { maximumFractionDigits: 2 })}${s.unit ?? ""}`}
              </div>
            </Col>
          ))}
        </Row>
      </Card>

      {/* 2. 足球场图 + 历史估值通道（带 P25/P50/P75 参照线） */}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={10}>
          <Card
            size="small"
            title="投行估值足球场图（Football Field）"
            extra={
              stock.latestPrice != null ? (
                <Tag color="error">现价 {fmtFixed(stock.latestPrice, 2)}</Tag>
              ) : null
            }
          >
            {footballBars ? (
              <div style={{ paddingTop: 6 }}>
                {footballBars.rows.map((r) => {
                  const left = footballBars.pct(r.lo);
                  const width = Math.max(4, footballBars.pct(r.hi) - left);
                  return (
                    <div className="company-ff-row" key={r.label}>
                      <Typography.Text type="secondary">{r.label}</Typography.Text>
                      <div className="company-ff-track">
                        <div
                          className="company-ff-bar"
                          style={{ left: `${left}%`, width: `${width}%`, background: r.color }}
                        />
                        <div
                          className="company-ff-cur"
                          style={{ left: `${footballBars.pct(footballBars.price)}%` }}
                          title={`当前价 ${fmtFixed(footballBars.price, 2)}`}
                        />
                      </div>
                      <span className="num" style={{ textAlign: "right", color: colors.textSecondary }}>
                        {fmtFixed(r.lo, 1)}~{fmtFixed(r.hi, 1)}
                      </span>
                    </div>
                  );
                })}
                <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                  竖红线为当前价；结合 52 周区间、历史 3 年 PE 带与申万同行中位数测算。
                </Typography.Text>
              </div>
            ) : (
              <Empty description="缺少 EPS 或历史估值样本，暂无法绘制足球场图" />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={14}>
          <Card
            size="small"
            title="估值历史走势（含 P25 / P50 / P75 通道）"
            extra={
              <Space wrap size={6}>
                <Segmented
                  size="small"
                  options={METRICS}
                  value={metric}
                  onChange={(v) => setMetric(v as ValuationMetric)}
                />
                <Segmented
                  size="small"
                  options={RANGES}
                  value={range}
                  onChange={(v) => setRange(v as ValuationRange)}
                />
              </Space>
            }
          >
            {mainQuery.isLoading ? (
              <div style={{ display: "flex", justifyContent: "center", padding: 36 }}><Spin /></div>
            ) : data && series.length ? (
              <>
                <EChart option={bandChartOption} height={260} />
                {currentPct != null && (
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 10 }}
                    message={`当前处于 ${METRIC_LABELS[metric] ?? metric} ${RANGE_LABELS[range]} 分位 ${fmtFixed(currentPct, 1, "%")}`}
                    description={`P25: ${fmtFixed(bands.p25, 2)} · 中位数: ${fmtFixed(bands.p50, 2)} · P75: ${fmtFixed(bands.p75, 2)} · 数据时间：${data.as_of ? formatCnDate(data.as_of) : "--"}`}
                  />
                )}
              </>
            ) : (
              <Empty description="暂无估值历史数据" />
            )}
          </Card>
        </Col>
      </Row>

      {/* 3. 自动同业可比估值表（申万 L3 Auto-Comps） */}
      <Card
        size="small"
        title={`自动同业可比估值表（Auto-Comps · ${analysis?.peers.industry_name ?? "申万三级"}）`}
        extra={
          <Space size={8}>
            {peerBench.pePrem != null && (
              <Tag color={peerBench.pePrem <= 0 ? "success" : "error"}>
                PE 相对同行 {fmtSigned(peerBench.pePrem, 1, "%")}
              </Tag>
            )}
            {excludedPeers.length > 0 && (
              <Button size="small" onClick={() => setExcludedPeers([])}>
                恢复剔除 ({excludedPeers.length})
              </Button>
            )}
          </Space>
        }
      >
        {activePeers.length ? (
          <Table<PeerMetricItem>
            size="small"
            rowKey="symbol"
            pagination={false}
            columns={peerColumns}
            dataSource={activePeers}
            scroll={{ x: "max-content" }}
            summary={() => (
              <Table.Summary.Row>
                <Table.Summary.Cell index={0}><strong>同行中位数（不含本股）</strong></Table.Summary.Cell>
                <Table.Summary.Cell index={1} align="right">--</Table.Summary.Cell>
                <Table.Summary.Cell index={2} align="right">--</Table.Summary.Cell>
                <Table.Summary.Cell index={3} align="right"><strong className="num">{fmtMultiple(peerBench.medPe, 1)}</strong></Table.Summary.Cell>
                <Table.Summary.Cell index={4} align="right"><strong className="num">{fmtMultiple(peerBench.medPb, 2)}</strong></Table.Summary.Cell>
                <Table.Summary.Cell index={5} align="right"><strong className="num">{fmtFixed(peerBench.medRoe, 1, "%")}</strong></Table.Summary.Cell>
                <Table.Summary.Cell index={6} align="right"><strong className="num">{fmtFixed(peerBench.medGm, 1, "%")}</strong></Table.Summary.Cell>
                <Table.Summary.Cell index={7} />
              </Table.Summary.Row>
            )}
          />
        ) : (
          <Empty description="暂无同行业可比公司数据" />
        )}
      </Card>

      {/* 4. PB-ROE 散点图 + 3x3 情景敏感性矩阵 */}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card size="small" title="估值-质量定位（PB vs ROE 散点）">
            {scatterOption ? <EChart option={scatterOption} height={260} /> : <Empty description="暂无同行 PB-ROE 样本" />}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card
            size="small"
            title="3×3 情景敏感性矩阵（隐含目标价与赔率）"
            extra={
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                基准 EPS(TTM): {fmtFixed(analysis?.eps_ttm, 2, "元")}
              </Typography.Text>
            }
          >
            {analysis?.eps_ttm && analysis.eps_ttm > 0 && stock.latestPrice ? (
              <>
                <Row gutter={12} style={{ marginBottom: 10 }}>
                  <Col span={12}>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      明年净利增速中枢：<strong className="num">{fmtSigned(growthMid, 0, "%")}</strong>
                    </Typography.Text>
                    <Slider min={-20} max={50} step={5} value={growthMid} onChange={setGrowthMid} />
                  </Col>
                  <Col span={12}>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      目标 PE 中枢：<strong className="num">{fmtMultiple(effectivePeMid, 0)}</strong>
                    </Typography.Text>
                    <Slider min={6} max={60} step={1} value={effectivePeMid} onChange={setPeMid} />
                  </Col>
                </Row>
                <table className="company-matrix">
                  <thead>
                    <tr>
                      <th>增速 \ PE</th>
                      {peSteps.map((pe) => (
                        <th key={pe} className="num">{fmtMultiple(pe, 0)}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {gSteps.map((g, gi) => (
                      <tr key={g}>
                        <th className="num">{fmtSigned(g, 0, "%")}</th>
                        {peSteps.map((pe, pi) => {
                          const target = (analysis.eps_ttm as number) * (1 + g / 100) * pe;
                          const upside = ((target / (stock.latestPrice as number)) - 1) * 100;
                          return (
                            <td
                              key={pe}
                              className={gi === 1 && pi === 1 ? "company-matrix--base" : undefined}
                            >
                              <div className="num" style={{ fontWeight: 700 }}>{fmtFixed(target, 2)}</div>
                              <div
                                className="num"
                                style={{
                                  fontSize: 11,
                                  color: upside >= 0 ? colors.up : colors.down,
                                }}
                              >
                                {fmtSigned(upside, 1, "%")}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            ) : (
              <Empty description="当前 TTM EPS 为负或缺失，无法构建 PE 情景矩阵" />
            )}
          </Card>
        </Col>
      </Row>
    </div>
  );
}
