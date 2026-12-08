import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Breadcrumb, Button, Card, Empty, Space, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { StockTable } from "@/features/market/components/StockTable";
import {
  customTagSuffix, fetchSwIndustryTree,
  fetchSwLevel2Stocks, fetchSwLevel2StocksEnriched,
  fetchSwLevel3Stocks, fetchSwLevel3StocksEnriched,
} from "@/shared/api/swIndustry";
import { fetchIndustryLevel } from "@/shared/api/swDrilldown";
import { IndustryMetricStrip } from "@/features/market/components/IndustryMetricStrip";
import { fetchIndustries } from "@/shared/api/industryResearch";
import { useAuthStore } from "@/features/auth";
import { IndustryScd2Header, useSortedEnrichedStocks } from "@/pages/market-industry-level2/drillShared";

export default function IndustryLevel3Page() {
  const navigate = useNavigate();
  const { level1Code = "", level2Code = "" } = useParams();
  const { hasPermission } = useAuthStore();
  const [selectedLevel3Code, setSelectedLevel3Code] = useState<string | undefined>();

  const { data: tree = [], isLoading: treeLoading } = useQuery({ queryKey: ["market", "sw-industry-tree"], queryFn: fetchSwIndustryTree });
  const level1 = useMemo(() => tree.find((n) => n.code === level1Code), [tree, level1Code]);
  const level2 = useMemo(() => level1?.children.find((n) => n.code === level2Code), [level1, level2Code]);

  const { data: drill } = useQuery({
    queryKey: ["sw-drill-levels", 3, level1Code, level2Code],
    queryFn: () => fetchIndustryLevel(3, { level1Code, level2Code }),
    enabled: Boolean(level1Code && level2Code), staleTime: 60_000,
  });
  const metricsByCode = useMemo(() => new Map((drill?.items ?? []).map((it) => [it.code, it.metrics])), [drill?.items]);

  const { data: productizedIndustries = [] } = useQuery({
    queryKey: ["industries"], queryFn: fetchIndustries, enabled: hasPermission("research:read"), staleTime: 5 * 60_000,
  });
  const workbenchIndustry = useMemo(() => {
    const codes = selectedLevel3Code ? [selectedLevel3Code] : (level2?.children.map((c) => c.code) ?? []);
    return productizedIndustries.find((ind) => ind.swL3Codes.some((c) => codes.includes(c)));
  }, [productizedIndustries, selectedLevel3Code, level2]);

  const hasL12 = Boolean(level1Code && level2Code);
  const { data: baseL2 = [], isLoading: l2Loading } = useQuery({
    queryKey: ["sw-level2-stocks", level1Code, level2Code], queryFn: () => fetchSwLevel2Stocks(level1Code, level2Code), enabled: hasL12,
  });
  const { data: baseL3 = [], isLoading: l3Loading } = useQuery({
    queryKey: ["sw-level3-stocks", level1Code, level2Code, selectedLevel3Code],
    queryFn: () => fetchSwLevel3Stocks(level1Code, level2Code, selectedLevel3Code ?? ""),
    enabled: Boolean(hasL12 && selectedLevel3Code),
  });
  const { data: enrL2 = [] } = useQuery({
    queryKey: ["sw-level2-stocks-enriched", level1Code, level2Code],
    queryFn: () => fetchSwLevel2StocksEnriched(level1Code, level2Code),
    enabled: Boolean(hasL12 && baseL2.length > 0), staleTime: 30_000, refetchOnWindowFocus: false,
  });
  const { data: enrL3 = [] } = useQuery({
    queryKey: ["sw-level3-stocks-enriched", level1Code, level2Code, selectedLevel3Code],
    queryFn: () => fetchSwLevel3StocksEnriched(level1Code, level2Code, selectedLevel3Code ?? ""),
    enabled: Boolean(hasL12 && selectedLevel3Code && baseL3.length > 0), staleTime: 30_000, refetchOnWindowFocus: false,
  });

  const { stocks, sort, onTableChange } = useSortedEnrichedStocks(selectedLevel3Code ? baseL3 : baseL2, selectedLevel3Code ? enrL3 : enrL2);

  if (!level1 || !level2) {
    return <Card>{treeLoading ? <Typography.Text type="secondary">行业数据加载中...</Typography.Text> : <Empty description="未找到对应的行业层级" />}</Card>;
  }

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Breadcrumb items={[{ title: <Link to="/market">市场</Link> }, { title: <Link to={`/market/industry/${level1.code}`}>{level1.name}</Link> }, { title: level2.name }]} />
      <IndustryScd2Header meta={drill} />
      {drill?.parent && (
        <Card title={`${level2.name} · 7 项行情字段（二级聚合）`} size="small"><IndustryMetricStrip metrics={drill.parent.metrics} /></Card>
      )}
      {workbenchIndustry && (
        <Card size="small">
          <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <Typography.Text>
              <b>{workbenchIndustry.name}</b>
              <span style={{ color: "var(--text-secondary)", marginLeft: 8 }}>已产品化 — 周期信号 / 指标带 / 标的分析</span>
            </Typography.Text>
            <Button type="primary" size="small" onClick={() => navigate(`/industry/${workbenchIndustry.key}`)}>进入投研工作台</Button>
          </div>
        </Card>
      )}
      <Card title={`${level2.name} · 三级行业`} size="small" extra={<Typography.Text type="secondary">点击三级进入末级成分股页（含 7 项字段与 SCD2 归属）</Typography.Text>}>
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          <Space wrap>
            <Tag.CheckableTag checked={!selectedLevel3Code} onChange={(c) => c && setSelectedLevel3Code(undefined)}>查看二级全部</Tag.CheckableTag>
            {level2.children.map((level3) => (
              <Tag.CheckableTag key={level3.code} checked={selectedLevel3Code === level3.code} onChange={(c) => c && setSelectedLevel3Code(level3.code)}>
                {level3.name} ({level3.officialCount}){customTagSuffix(level3) ? ` ${customTagSuffix(level3)}` : ""}
              </Tag.CheckableTag>
            ))}
          </Space>
          <Space direction="vertical" size={4} style={{ width: "100%" }}>
            {level2.children.map((level3) => (
              <Space key={level3.code} size={12} wrap>
                <Link to={`/market/industry/${level1Code}/${level2Code}/${level3.code}`}>{level3.name} · 成分股</Link>
                {metricsByCode.get(level3.code) && <IndustryMetricStrip metrics={metricsByCode.get(level3.code) ?? null} compact />}
              </Space>
            ))}
          </Space>
        </Space>
      </Card>
      <Card
        title={`${selectedLevel3Code ? (level2.children.find((i) => i.code === selectedLevel3Code)?.name ?? "三级行业") : level2.name} · 个股最新信息`}
        size="small"
        extra={<Tag color={selectedLevel3Code ? "purple" : "blue"}>{selectedLevel3Code ? "三级" : "二级"}</Tag>}
      >
        {stocks.length > 0 ? (
          <StockTable data={stocks} onChange={onTableChange} sortBy={sort.sortBy} sortOrder={sort.sortOrder === "asc" ? "ascend" : "descend"} loading={selectedLevel3Code ? l3Loading : l2Loading} />
        ) : <Empty description="暂无个股数据" />}
      </Card>
    </Space>
  );
}
