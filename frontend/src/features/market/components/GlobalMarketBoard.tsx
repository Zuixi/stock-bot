import { Card, Col, Row, Skeleton, Tag } from "antd";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { fetchGlobalIndices, type GlobalIndexCard } from "@/shared/api/marketData";
import { GlobalIndexCardView } from "./GlobalIndexCardView";
import { useMarketPolling } from "../hooks/useMarketPolling";
import "./GlobalMarketBoard.css";

const STALE_TIME = 60 * 1000;

interface MarketGroupSpec {
  key: string;
  label: string;
  match: (i: GlobalIndexCard) => boolean;
}

const GROUPS: MarketGroupSpec[] = [
  { key: "US", label: "美国市场", match: (i) => i.market === "US" },
  { key: "HK", label: "香港市场", match: (i) => i.market === "HK" },
  {
    key: "OTHER",
    label: "其他市场",
    match: (i) => i.market === "SG" || i.market === "JP" || i.market === "KR",
  },
];

/**
 * 海外市场看板：按「美国市场 / 香港市场 / 其他市场」三组同屏直出（不再折叠在亚洲/美洲 Tab 后）。
 */
export function GlobalMarketBoard() {
  const { refetchInterval } = useMarketPolling("global-index");
  const { data: indices = [], isLoading } = useQuery({
    queryKey: ["market", "global-indices"],
    queryFn: fetchGlobalIndices,
    staleTime: STALE_TIME,
    refetchInterval,
  });

  return (
    <Card
      title="海外市场"
      size="small"
      extra={<Link to="/market/global">全球市场与跨市场标的 →</Link>}
    >
      {isLoading ? (
        <Row gutter={[12, 12]}>
          {Array.from({ length: 6 }, (_, i) => (
            <Col key={i} xs={24} sm={12} xl={8}>
              <Skeleton active paragraph={{ rows: 2 }} />
            </Col>
          ))}
        </Row>
      ) : (
        <div className="global-board-groups">
          {GROUPS.map((group) => {
            const list = indices.filter(group.match);
            return (
              <div key={group.key} className="global-board-group">
                <div className="global-board-group__title">{group.label}</div>
                <Row gutter={[12, 12]}>
                  {list.map((item) => (
                    <Col
                      key={item.tsCode}
                      xs={24}
                      sm={group.key === "US" ? 12 : 24}
                      xl={group.key === "US" ? 8 : 12}
                    >
                      <div className="global-board-card-wrap">
                        <GlobalIndexCardView index={item} />
                        {item.market === "SG" ? (
                          <div className="global-board-card-wrap__tag">
                            <Tag color="orange" style={{ marginInlineEnd: 0, fontSize: 11 }}>
                              新加坡 · CNY 夜盘
                            </Tag>
                          </div>
                        ) : null}
                      </div>
                    </Col>
                  ))}
                </Row>
              </div>
            );
          })}
        </div>
      )}
    </Card>
  );
}
