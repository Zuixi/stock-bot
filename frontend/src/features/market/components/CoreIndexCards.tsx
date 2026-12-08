import { Card, Col, Row, Skeleton } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchGlobalIndices } from "@/shared/api/marketData";
import type { GlobalIndexCard } from "@/shared/api/marketData";
import { GlobalIndexCardView } from "./GlobalIndexCardView";
import { CORE_TS_CODES, pickCoreIndices } from "./coreIndices";
import { useMarketPolling } from "../hooks/useMarketPolling";

const STALE_TIME = 60 * 1000;

const CN_CORE_KEY = ["market", "global-indices", "cn"] as const;
const CN_CORE_COUNT = CORE_TS_CODES.length;
const isCnIndex = (i: GlobalIndexCard) => i.market === "CN";
const selectCnCore = (rows: GlobalIndexCard[]) => pickCoreIndices(rows, CN_CORE_COUNT, isCnIndex);

/**
 * A股主要指数卡：9 大宽基指数的 TV ticker 卡阵列。
 *
 * 轮询走 `"session"` 模式（A 股时段：开市 30s，休市不轮询）。
 */
export function CoreIndexCards() {
  const { refetchInterval } = useMarketPolling();
  const { data: core = [], isLoading } = useQuery({
    queryKey: CN_CORE_KEY,
    queryFn: fetchGlobalIndices,
    staleTime: STALE_TIME,
    refetchInterval,
    select: selectCnCore,
  });

  return (
    <Card title="主要指数" size="small">
      {isLoading ? (
        <Row gutter={[12, 12]}>
          {Array.from({ length: CN_CORE_COUNT }, (_, i) => (
            <Col key={i} xs={24} sm={12} md={8} xl={8}>
              <Skeleton active paragraph={{ rows: 2 }} />
            </Col>
          ))}
        </Row>
      ) : core.length === 0 ? (
        <div
          style={{
            height: 96,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            color: "var(--text-secondary)",
          }}
        >
          暂无A股指数数据
        </div>
      ) : (
        <Row gutter={[12, 12]}>
          {core.map((i) => (
            <Col key={i.tsCode} xs={24} sm={12} md={8} xl={8}>
              <GlobalIndexCardView index={i} />
            </Col>
          ))}
        </Row>
      )}
    </Card>
  );
}
