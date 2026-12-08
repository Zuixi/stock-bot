import { useMemo } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Breadcrumb, Card, Col, Empty, Row, Space, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { StockTable } from "@/features/market/components/StockTable";
import { customTagSuffix, fetchSwIndustryTree, fetchSwLevel1Stocks, fetchSwLevel1StocksEnriched } from "@/shared/api/swIndustry";
import { fetchIndustryLevel } from "@/shared/api/swDrilldown";
import { IndustryMetricStrip } from "@/features/market/components/IndustryMetricStrip";
import { IndustryScd2Header, useSortedEnrichedStocks } from "./drillShared";

export default function IndustryLevel2Page() {
  const navigate = useNavigate();
  const { level1Code = "" } = useParams();

  const { data: tree = [], isLoading: treeLoading } = useQuery({ queryKey: ["market", "sw-industry-tree"], queryFn: fetchSwIndustryTree });
  const { data: basicStocks = [], isLoading: stocksLoading } = useQuery({
    queryKey: ["sw-level1-stocks", level1Code], queryFn: () => fetchSwLevel1Stocks(level1Code), enabled: Boolean(level1Code),
  });
  const { data: enrichedStocks = [] } = useQuery({
    queryKey: ["sw-level1-stocks-enriched", level1Code], queryFn: () => fetchSwLevel1StocksEnriched(level1Code),
    enabled: Boolean(level1Code && basicStocks.length > 0), staleTime: 30_000, refetchOnWindowFocus: false,
  });
  const { data: drill } = useQuery({
    queryKey: ["sw-drill-levels", 2, level1Code], queryFn: () => fetchIndustryLevel(2, { level1Code }),
    enabled: Boolean(level1Code), staleTime: 60_000,
  });

  const level1 = useMemo(() => tree.find((n) => n.code === level1Code), [tree, level1Code]);
  const metricsByCode = useMemo(() => new Map((drill?.items ?? []).map((it) => [it.code, it.metrics])), [drill?.items]);
  const { stocks: displayStocks, sort, onTableChange } = useSortedEnrichedStocks(basicStocks, enrichedStocks);

  if (!level1) {
    return <Card>{treeLoading ? <Typography.Text type="secondary">行业数据加载中...</Typography.Text> : <Empty description="未找到对应的一级行业" />}</Card>;
  }

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Breadcrumb items={[{ title: <Link to="/market">市场</Link> }, { title: <Link to="/market/industry">申万一级</Link> }, { title: level1.name }]} />
      <IndustryScd2Header meta={drill} />
      {drill?.parent && (
        <Card title={`${level1.name} · 7 项行情字段（一级聚合）`} size="small"><IndustryMetricStrip metrics={drill.parent.metrics} /></Card>
      )}
      <Card title={`${level1.name} · 二级行业`} size="small" extra={<Typography.Text type="secondary">点击二级行业进入详情页面</Typography.Text>}>
        {level1.children.length === 0 ? <Empty description="暂无子分组" /> : (
          <Row gutter={[12, 12]}>
            {level1.children.map((level2) => (
              <Col key={level2.code} xs={24} sm={12} lg={8}>
                <Card hoverable size="small" onClick={() => navigate(`/market/industry/${level1.code}/${level2.code}`)}>
                  <Space direction="vertical" size={8} style={{ width: "100%" }}>
                    <Typography.Text strong>{level2.name}</Typography.Text>
                    <Space size={8}>
                      <Tag color="blue">{level2.officialCount} 只个股</Tag>
                      {customTagSuffix(level2) && <Typography.Text type="secondary" style={{ fontSize: 12 }}>{customTagSuffix(level2)}</Typography.Text>}
                      <Typography.Text type="secondary" style={{ fontSize: 12 }}>{level2.children.length} 个三级行业</Typography.Text>
                    </Space>
                    {metricsByCode.get(level2.code) && <IndustryMetricStrip metrics={metricsByCode.get(level2.code) ?? null} compact />}
                  </Space>
                </Card>
              </Col>
            ))}
          </Row>
        )}
      </Card>
      <Card title={`${level1.name} · 个股最新信息`} size="small" extra={<Tag color="blue">一级</Tag>}>
        <StockTable data={displayStocks} onChange={onTableChange} sortBy={sort.sortBy} sortOrder={sort.sortOrder === "asc" ? "ascend" : "descend"} loading={stocksLoading} />
      </Card>
    </Space>
  );
}
