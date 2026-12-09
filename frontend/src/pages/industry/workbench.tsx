import { useQuery } from "@tanstack/react-query";
import { Breadcrumb, Card, Col, Empty, Row, Tabs, Tag, Typography } from "antd";
import { Link, useParams } from "react-router-dom";
import { StateWrapper } from "@/shared/ui/StateWrapper";
import { COLORS } from "@/app/theme";
import { fetchIndustryDashboard, type Dashboard } from "@/shared/api/industryResearch";
import { IndicatorStrip } from "@/features/industry-research/components/IndicatorStrip";
import { IndicatorGrid } from "@/features/industry-research/components/IndicatorGrid";
import { CyclePhaseStrip } from "@/features/industry-research/components/CyclePhaseStrip";
import { SignalPanel } from "@/features/industry-research/components/SignalPanel";
import { PositionAdviceBar } from "@/features/industry-research/components/PositionAdviceBar";
import { PriceCostChart } from "@/features/industry-research/components/PriceCostChart";
import { CostScissorsChart } from "@/features/industry-research/components/CostScissorsChart";
import { SowTrendChart } from "@/features/industry-research/components/SowTrendChart";
import { SourceBadge } from "@/features/industry-research/components/SourceBadge";
import { CompanyComparisonTable } from "@/features/industry-research/components/CompanyComparisonTable";
import { SecuritiesTables } from "@/features/industry-research/components/SecuritiesTables";
import { KnowledgeTab } from "@/features/industry-research/components/KnowledgeTab";
import { SIGNAL_TEXT_COLORS } from "@/features/industry-research/constants";

const extraText = (t: string) => <span style={{ fontSize: 11.5, color: "#86909c" }}>{t}</span>;
const pill = { borderRadius: 14, padding: "2px 12px" } as const;

function Workbench({ dashboard }: { dashboard: Dashboard }) {
  const { industry, cycle, signal } = dashboard;
  const signalColor = SIGNAL_TEXT_COLORS[signal.signalType] ?? COLORS.flat;
  const phaseLabel = cycle.phases.find((p) => p.key === cycle.phase)?.label ?? cycle.phase;

  const tabItems = [
    {
      key: "dashboard", label: "投资看板",
      children: (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <IndicatorStrip metrics={dashboard.strip} />
          <Row gutter={[16, 16]}>
            <Col xs={24} lg={14}>
              <Card size="small" title="猪周期阶段定位" extra={extraText("判定因子：猪粮比 · 能繁产能 · 行业盈亏")}>
                <CyclePhaseStrip cycle={cycle} />
                {dashboard.trends?.price_vs_cost ? (
                  <div style={{ marginTop: 12, paddingTop: 10, borderTop: "1px dashed var(--border)" }}>
                    <CostScissorsChart trend={dashboard.trends.price_vs_cost} />
                  </div>
                ) : null}
              </Card>
            </Col>
            <Col xs={24} lg={10}>
              <Card size="small" title="交易信号面板" extra={extraText("规则引擎 · 信号历史可回测")}>
                <SignalPanel current={signal} history={dashboard.signalHistory} />
              </Card>
            </Col>
            <Col xs={24} lg={14}>
              <Card size="small" title="生猪价格 vs 行业成本" extra={extraText("月度 · 元/kg")}>
                {dashboard.trends?.price_vs_cost ? (
                  <PriceCostChart trend={dashboard.trends.price_vs_cost} />
                ) : (
                  <Empty description="暂无价格与成本趋势数据" />
                )}
              </Card>
            </Col>
            <Col xs={24} lg={10}>
              <Card size="small" title="仓位管理建议" extra={extraText("随信号联动 · 非投资建议")}>
                <PositionAdviceBar positions={signal.positions} />
              </Card>
            </Col>
            <Col xs={24} lg={14}>
              <Card size="small" title="能繁母猪存栏趋势" extra={<SourceBadge tier="official" />}>
                {dashboard.trends?.sow_inventory ? (
                  <SowTrendChart trend={dashboard.trends.sow_inventory} />
                ) : (
                  <Empty description="暂无产能趋势数据" />
                )}
              </Card>
            </Col>
            <Col xs={24} lg={10}>
              <Card size="small" title="核心指标速览" extra={extraText(`${dashboard.quickView.length} 项`)}>
                <IndicatorGrid metrics={dashboard.quickView} />
              </Card>
            </Col>
          </Row>
        </div>
      ),
    },
    { key: "knowledge", label: "行业知识库", children: <KnowledgeTab industryKey={industry.key} /> },
    {
      key: "tracking", label: "行情调研追踪",
      children: (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <Card size="small" title="标的分析 · 成分股对比" extra={extraText("点击行进入个股详情 · 公司指标列由 registry 下发")}>
            <CompanyComparisonTable industryKey={industry.key} />
          </Card>
          <SecuritiesTables industryKey={industry.key} />
        </div>
      ),
    },
    { key: "trading", label: "交易管理", children: <Empty description="交易决策 / 策略管理 — 规划中" /> },
  ];

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          {industry.name}<span style={{ fontSize: 15, fontWeight: 500, color: "#4e5969", marginLeft: 10 }}>投研工作台</span>
        </Typography.Title>
        <div style={{ marginLeft: "auto", display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <Tag color="#12213c" style={{ ...pill, color: "#fff", border: "none" }}>周期阶段 {phaseLabel}</Tag>
          <Tag color="gold" style={pill}>当前信号 <b style={{ color: signalColor }}>{signal.signalType}</b></Tag>
          <Tag style={{ ...pill, color: "#86909c" }}>数据截至 {dashboard.asOf}</Tag>
          {dashboard.dataSource === "mock" && <Tag style={{ ...pill, color: "#86909c", borderStyle: "dashed" }}>演示数据源：mock</Tag>}
        </div>
      </div>
      <Tabs style={{ marginTop: 12 }} defaultActiveKey="dashboard" items={tabItems} tabBarStyle={{ marginBottom: 4 }} />
    </div>
  );
}

export default function ResearchWorkbenchPage() {
  const { industryKey = "pig" } = useParams();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["industry-dashboard", industryKey], queryFn: () => fetchIndustryDashboard(industryKey), staleTime: 60_000,
  });
  return (
    <div style={{ maxWidth: 1720, margin: "0 auto" }}>
      <Breadcrumb style={{ marginBottom: 10, fontSize: 13 }} items={[{ title: <Link to="/industry">行业分析</Link> }, { title: "工作台" }]} />
      <StateWrapper loading={isLoading} error={error} onRetry={refetch} empty={!data}>
        {data && <Workbench dashboard={data} />}
      </StateWrapper>
    </div>
  );
}
