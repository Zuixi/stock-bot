import { useMemo, useState } from "react";
import { Card, List, Segmented, Space, Spin, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ChangeText, FreshnessNote } from "@/shared/ui";
import { fetchHotBoards, type HotBoardCategory } from "@/shared/api/market";
import { hotBoardDegradedText } from "@/shared/api/marketEnvelope";
import { useMarketPolling } from "../hooks/useMarketPolling";
import { BoardDrilldownDrawer, type BoardDrilldownTarget } from "./BoardDrilldownDrawer";

const CATEGORIES: Array<{ value: HotBoardCategory; label: string }> = [
  { value: "industry", label: "行业板块" },
  { value: "concept", label: "概念板块" },
  { value: "region", label: "地域板块" },
];

export function HotSectors() {
  const [category, setCategory] = useState<HotBoardCategory>("industry");
  const [boardTarget, setBoardTarget] = useState<BoardDrilldownTarget | null>(null);
  const { refetchInterval } = useMarketPolling();
  const { data: env, isLoading } = useQuery({
    queryKey: ["market", "hot-boards", category],
    queryFn: () => fetchHotBoards(category),
    staleTime: 5 * 60_000,
    refetchInterval,
  });

  const rows = useMemo(
    () => [...(env?.items ?? [])].sort((a, b) => Math.abs(b.changePercent) - Math.abs(a.changePercent)).slice(0, 6),
    [env?.items],
  );
  const degradedText = env ? hotBoardDegradedText(env.source, env.degradedReason) : null;
  const catLabel = CATEGORIES.find((c) => c.value === category)?.label ?? "热门板块";

  return (
    <Card title="A股热门板块" size="small" extra={<Link to={`/market/hot-sectors/${category}`}>查看全部</Link>}>
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        <Segmented block value={category} options={CATEGORIES} onChange={(v) => setCategory(v as HotBoardCategory)} />
        <Spin spinning={isLoading}>
          <FreshnessNote asOf={env?.asOf} quality={env?.asOfQuality} />
          {degradedText ? <Tag color="warning" style={{ marginTop: 4 }}>{degradedText}</Tag> : null}
          <List
            size="small" dataSource={rows}
            renderItem={(item) => {
              const content = (
                <div className="hot-board-row">
                  <Typography.Text strong style={{ width: 96 }}>{item.name}</Typography.Text>
                  <Typography.Text type="secondary" style={{ width: 52 }}>{item.code}</Typography.Text>
                  <ChangeText value={item.changePercent} style={{ width: 76 }} />
                  <Typography.Text type="secondary" style={{ fontSize: 12, flex: 1 }}>
                    上涨 {item.upCount} | 平盘 {item.flatCount} | 下跌 {item.downCount}
                  </Typography.Text>
                  <div style={{ display: "flex", gap: 4 }}>
                    {(item.leaders ?? []).slice(0, 2).map((s) => (
                      <Tag key={s.symbol} color={s.changePercent > 0 ? "red" : "green"} style={{ margin: 0, fontSize: 11 }}>
                        {s.name} {s.changePercent > 0 ? "+" : ""}{s.changePercent.toFixed(2)}%
                      </Tag>
                    ))}
                  </div>
                </div>
              );
              return (
                <List.Item style={{ padding: "8px 0" }}>
                  {item.code ? (
                    <button type="button" className="hot-board-row__button" onClick={() => setBoardTarget({ code: item.code, name: item.name })}>
                      {content}
                    </button>
                  ) : content}
                </List.Item>
              );
            }}
          />
        </Spin>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>{catLabel}：点击条目可查看该板块成分股。</Typography.Text>
      </Space>
      <BoardDrilldownDrawer board={boardTarget} open={boardTarget !== null} onClose={() => setBoardTarget(null)} />
    </Card>
  );
}
