import { Card, Col, Row, Skeleton, Tabs } from "antd";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { fetchGlobalIndices } from "@/shared/api/marketData";
import { GlobalIndexCardView } from "./GlobalIndexCardView";
import { useMarketPolling } from "../hooks/useMarketPolling";

const REGIONS = [{ key: "asia", label: "亚洲" }, { key: "americas", label: "美洲" }] as const;

export function GlobalMarketBoard() {
  const { refetchInterval } = useMarketPolling("global-index");
  const { data: indices = [], isLoading } = useQuery({
    queryKey: ["market", "global-indices"], queryFn: fetchGlobalIndices, staleTime: 60_000, refetchInterval,
  });

  return (
    <Card title="全球指数" size="small" extra={<Link to="/market/global">全球市场与跨市场标的 →</Link>}>
      <Tabs
        defaultActiveKey="asia"
        items={REGIONS.map((r) => ({
          key: r.key, label: r.label,
          children: (
            <Row gutter={[12, 12]}>
              {isLoading
                ? Array.from({ length: 6 }, (_, i) => <Col key={i} xs={24} sm={8} xl={4}><Skeleton active paragraph={{ rows: 2 }} /></Col>)
                : indices.filter((i) => i.region === r.key).map((i) => <Col key={i.tsCode} xs={24} sm={8} xl={4}><GlobalIndexCardView index={i} /></Col>)}
            </Row>
          ),
        }))}
      />
    </Card>
  );
}
