import { Card, Col, Row, Skeleton } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchGlobalIndices, type GlobalIndexCard } from "@/shared/api/marketData";
import { GlobalIndexCardView } from "./GlobalIndexCardView";
import { CORE_TS_CODES, pickCoreIndices } from "./coreIndices";
import { useMarketPolling } from "../hooks/useMarketPolling";

const CN_CORE_KEY = ["market", "global-indices", "cn"] as const;
const selectCnCore = (rows: GlobalIndexCard[]) => pickCoreIndices(rows, CORE_TS_CODES.length, (i) => i.market === "CN");

export function CoreIndexCards() {
  const { refetchInterval } = useMarketPolling();
  const { data: core = [], isLoading } = useQuery({
    queryKey: CN_CORE_KEY, queryFn: fetchGlobalIndices, staleTime: 60_000, refetchInterval, select: selectCnCore,
  });

  return (
    <Card title="A股核心指数" size="small">
      {isLoading ? (
        <Row gutter={[12, 12]}>
          {Array.from({ length: 6 }, (_, i) => <Col key={i} xs={24} sm={8} xl={4}><Skeleton active paragraph={{ rows: 2 }} /></Col>)}
        </Row>
      ) : core.length === 0 ? (
        <div style={{ height: 96, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text-secondary)" }}>暂无A股指数数据</div>
      ) : (
        <Row gutter={[12, 12]}>
          {core.map((i) => <Col key={i.tsCode} xs={24} sm={8} xl={4}><GlobalIndexCardView index={i} /></Col>)}
        </Row>
      )}
    </Card>
  );
}
