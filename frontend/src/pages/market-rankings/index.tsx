import { useMemo } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { Alert, Breadcrumb, Card, Descriptions, Skeleton, Space, Table, Tabs, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChangeText, SectionCard } from "@/shared/ui";
import {
  fetchRankingBoard, isRankingBoardKey, RANKING_BOARD_LIMIT, RANKING_BOARD_TABS, RANKING_CATEGORY_LABEL,
  type RankingBoardItem, type RankingBoardKey,
} from "@/features/market/rankings";
import { useMarketPolling } from "@/features/market/hooks/useMarketPolling";

const { Paragraph } = Typography;
const CALIBER_LABELS = [
  { key: "tradeDate", label: "① 以哪个交易日为准" },
  { key: "financialPeriod", label: "② 用的是哪期财务数据" },
  { key: "sampleScope", label: "③ 是否含次新股 / ST" },
] as const;

const fmtNum = (v: number | null | undefined, grouping = true) =>
  v == null || Number.isNaN(v) ? "--" : v.toLocaleString(grouping ? "zh-CN" : "en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: grouping });

function RankingBoardTable({ items, sortDirection, loading, onRowClick }: { items: RankingBoardItem[]; sortDirection: "DESC" | "ASC"; loading?: boolean; onRowClick: (s: string) => void }) {
  const isMonthly = items.some((i) => i.monthly_pct_chg != null);
  const columns: ColumnsType<RankingBoardItem> = [
    { title: "#", dataIndex: "rank", width: 64, align: "right", render: (r: number) => <span className="num">{r}</span> },
    {
      title: "标的", dataIndex: "name",
      render: (_, r) => (
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <span>{r.name}</span>
          <span style={{ color: "var(--text-secondary)", fontSize: 12 }}>{r.symbol}</span>
          {r.is_st && <Tag color="warning" style={{ marginInlineEnd: 0 }}>ST</Tag>}
          {r.is_new_stock && <Tag style={{ marginInlineEnd: 0 }}>次新</Tag>}
        </span>
      ),
    },
    isMonthly
      ? { title: sortDirection === "DESC" ? "月度涨幅" : "月度跌幅", dataIndex: "monthly_pct_chg", width: 120, align: "right", render: (v: number | null | undefined) => <ChangeText value={v} /> }
      : {
          title: "指标值", dataIndex: "metric", width: 180, align: "right",
          render: (_, r) => {
            const unit = (text: string, suffix: string) => <span className="num">{text} <span style={{ color: "var(--text-secondary)" }}>{suffix}</span></span>;
            if (r.n_income_attr_p != null) return unit(fmtNum(r.n_income_attr_p / 1e8), "亿元");
            if (r.roe != null) return unit(fmtNum(r.roe, false), "%");
            if (r.total_mv != null) return unit(fmtNum(r.total_mv / 1e4, false), "亿元");
            if (r.dv_ratio != null) return unit(fmtNum(r.dv_ratio, false), "%");
            return <span className="delta delta--flat">--</span>;
          },
        },
    { title: "最新价", dataIndex: "close", width: 100, align: "right", render: (v: number | null | undefined) => <span className="num">{fmtNum(v)}</span> },
    { title: "当日涨跌", dataIndex: "pct_chg", width: 110, align: "right", render: (v: number | null | undefined) => <ChangeText value={v} /> },
    ...(items.some((i) => i.financial_report) ? [{
      title: "财务期", dataIndex: "financial_report", width: 200,
      render: (_: unknown, r: RankingBoardItem) => !r.financial_report ? <span style={{ color: "var(--text-secondary)" }}>--</span> : (
        <span style={{ fontSize: 12 }}>
          {r.financial_report.reportType} {r.financial_report.endDate}<br />
          <span style={{ color: "var(--text-secondary)" }}>
            公告 {r.financial_report.annDate}{r.financial_report.annDateSource === "ann_date" ? "（公告日口径）" : ""}
          </span>
        </span>
      ),
    }] : []),
  ];

  return (
    <Table<RankingBoardItem>
      size="small" rowKey="symbol" columns={columns} dataSource={items} loading={loading} pagination={false} scroll={{ y: 560 }}
      onRow={(r) => ({ onClick: () => onRowClick(r.symbol), style: { cursor: "pointer" } })}
      locale={{ emptyText: "本榜口径下当前没有可排序标的" }}
    />
  );
}

export default function MarketRankingsPage() {
  const { key } = useParams<{ key: string }>();
  const navigate = useNavigate();
  const { refetchInterval } = useMarketPolling();
  const activeKey: RankingBoardKey | null = isRankingBoardKey(key) ? key : null;

  const { data, isLoading, isFetching, isError } = useQuery({
    queryKey: ["market", "ranking-board", activeKey],
    queryFn: () => fetchRankingBoard(activeKey as RankingBoardKey, RANKING_BOARD_LIMIT),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000, refetchInterval, enabled: activeKey !== null,
  });

  const tabItems = useMemo(
    () => (["valuation", "price", "financial"] as const).flatMap((c) => RANKING_BOARD_TABS.filter((t) => t.category === c).map((t) => ({ key: t.key, label: t.label }))),
    [],
  );

  if (activeKey === null) return <Navigate to={`/market/rankings/${RANKING_BOARD_TABS[0].key}`} replace />;
  const fewerThanLimit = data !== undefined && data.returnedRows < data.limit;

  return (
    <div style={{ padding: 16, display: "flex", flexDirection: "column", gap: 12 }}>
      <Breadcrumb items={[
        { title: <Link to="/market">市场</Link> },
        { title: "A股排行" },
        { title: data?.label ?? RANKING_BOARD_TABS.find((t) => t.key === activeKey)?.label },
      ]} />
      <Tabs activeKey={activeKey} onChange={(next) => navigate(`/market/rankings/${next}`)} items={tabItems} />

      <SectionCard id="ranking-board" title={data?.label ? `${data.label} 100 强` : "榜单"} asof={data?.asOf} quality={data?.asOfQuality}>
        {isError ? (
          <Alert type="warning" showIcon message="榜单数据暂不可用" description="请稍后重试；本页不提供本地缓存或估算值。" />
        ) : isLoading || !data ? (
          <Skeleton active paragraph={{ rows: 8 }} />
        ) : (
          <Space direction="vertical" size={12} style={{ width: "100%" }}>
            <Space size={8} wrap>
              <Tag color={data.category === "financial" ? "purple" : data.category === "price" ? "blue" : "cyan"}>{RANKING_CATEGORY_LABEL[data.category]}</Tag>
              <Tag>共 {data.eligibleRows} 只可参与排序 / 返回 {data.returnedRows} 条</Tag>
              {!data.isLatestTradingDay && <Tag color="orange">非最新交易日</Tag>}
              {data.truncatedTies && <Tag color="gold">榜尾并列</Tag>}
            </Space>
            {data.asOfReason && (
              <Paragraph type="secondary" style={{ margin: 0, fontSize: 12 }}>口径日判据：{data.asOfReason}（as_of_quality = {data.asOfQuality}）</Paragraph>
            )}
            {(fewerThanLimit || data.notes.length > 0) && (
              <Alert
                type="info" showIcon message={fewerThanLimit ? `不足 ${data.limit} 条` : "口径补充"}
                description={<ul style={{ margin: 0, paddingInlineStart: 18 }}>{data.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
              />
            )}
            <Card size="small" title="榜单口径">
              <Descriptions column={1} size="small" bordered>
                {CALIBER_LABELS.map(({ key: field, label }) => (
                  <Descriptions.Item key={field} label={label}>
                    <Paragraph style={{ margin: 0, whiteSpace: "pre-wrap" }}>{data.caliber?.[field] ?? "--"}</Paragraph>
                  </Descriptions.Item>
                ))}
              </Descriptions>
            </Card>
            <RankingBoardTable items={data.items} sortDirection={data.sortDirection} loading={isFetching} onRowClick={(s) => navigate(`/company/${s}`)} />
            <Paragraph type="secondary" style={{ margin: 0, fontSize: 12 }}>
              数值单位随榜（后端下发）：{data.metricUnit}。缺失一律显示「--」，**不以 0 顶替**——财务字段为空表示"该交易日尚无已公告期"，与"利润为 0"是两件事。
            </Paragraph>
          </Space>
        )}
      </SectionCard>
    </div>
  );
}
