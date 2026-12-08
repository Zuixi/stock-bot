import { useState } from "react";
import { Empty, Skeleton, Tabs } from "antd";
import { useQuery } from "@tanstack/react-query";
import { DataRow, DataRowList, SectionCard } from "@/shared/ui";
import { fetchRankings, type RankingType } from "@/shared/api/market";
import { fmtAmountParts } from "./format";
import { useMarketPolling } from "../hooks/useMarketPolling";

const TABS: Array<{ key: RankingType; label: string }> = [
  { key: "gainers", label: "涨幅榜" },
  { key: "losers", label: "跌幅榜" },
  { key: "amount", label: "成交额榜" },
  { key: "turnover_rate", label: "换手率榜" },
];

export function RankingMatrix() {
  const [active, setActive] = useState<RankingType>("gainers");
  const { refetchInterval } = useMarketPolling();
  const { data, isLoading, isError } = useQuery({
    queryKey: ["market", "rankings", active],
    queryFn: () => fetchRankings(active, 10),
    staleTime: 5 * 60_000, refetchInterval,
  });
  const rows = data?.items ?? [];

  return (
    <SectionCard id="rankings" title="今日榜单" moreHref="/market" moreText="进入行情页" asof={data?.asOf} quality={data?.asOfQuality}>
      <Tabs activeKey={active} onChange={(k) => setActive(k as RankingType)} items={TABS} />
      {isLoading ? (
        <Skeleton active paragraph={{ rows: 6 }} />
      ) : isError ? (
        <div style={{ padding: "24px 0", textAlign: "center", color: "var(--text-secondary)", fontSize: 13 }}>榜单数据暂不可用，请稍后重试</div>
      ) : rows.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无榜单数据" />
      ) : (
        /* 2 列密排（方案 A 2:1 工作台主栏）：10 行排成 5×2 完整矩形，消除旧版 3 列余 1 的缺角，
           同时为标的清单三元组留出舒适列宽（`variant="triplet"` 契约保持不变，跨表竖读对齐）。 */
        <DataRowList columns={2}>
          {rows.map((r) => {
            const amount = active === "amount" ? fmtAmountParts(r.amount) : undefined;
            const value = active === "amount" ? amount?.value : active === "turnover_rate" ? r.turnover_rate?.toFixed(2) : r.close?.toFixed(2);
            const unit = active === "amount" ? amount?.unit : active === "turnover_rate" ? "%" : "元";
            return (
              <DataRow
                key={r.symbol} title={r.name} ticker={r.symbol} value={value} unit={unit}
                valuePlaceholder="--" variant="triplet" changePlaceholder="--" delta={r.pct_chg} href={`/company/${r.symbol}`}
              />
            );
          })}
        </DataRowList>
      )}
    </SectionCard>
  );
}
