import { useMemo, useState } from "react";
import { Breadcrumb, Card, Col, Row, Segmented, Space, Table, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import type { ColumnsType } from "antd/es/table";
import { Link } from "react-router-dom";
import { DegradedNotice, SectionCard } from "@/shared/ui";
import { fetchGlobalIndices, type GlobalIndexCard } from "@/shared/api/marketData";
import { DataSourceBadge, PriceSourceBadge } from "@/features/market/components/DataSourceBadge";
import { useMarketPolling } from "@/features/market/hooks/useMarketPolling";
import "./market-global.css";

const MARKET_ORDER = ["US", "HK", "JP", "KR", "SG", "CN"] as const;
const MARKET_LABEL: Record<string, string> = {
  US: "美国市场", HK: "香港市场", JP: "日本市场", KR: "韩国市场", SG: "新加坡市场", CN: "A 股市场（参照）",
};
const marketLabel = (m: string) => MARKET_LABEL[m] ?? `${m} 市场`;
const fmtPrice = (v: number | null) =>
  v == null ? "—" : v.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const MARKET_MARKER: Record<string, (row: GlobalIndexCard) => React.ReactNode> = {
  SG: (row) => (
    <Space size={4}>
      <Tag color="orange" style={{ marginInlineEnd: 0 }}>新加坡</Tag>
      {row.currency === "CNY" && <Tag color="volcano" style={{ marginInlineEnd: 0 }}>CNY 夜盘</Tag>}
    </Space>
  ),
};

const PctText = ({ card }: { card: GlobalIndexCard }) => {
  if (card.pctChange == null) return <span>—</span>;
  const color = card.pctChange > 0 ? "var(--up)" : card.pctChange < 0 ? "var(--down)" : "var(--text-secondary)";
  return (
    <span className="num" style={{ color }}>
      {card.pctChange > 0 ? "+" : ""}{card.pctChange.toFixed(2)}%
      {card.change != null && <span style={{ marginLeft: 6, fontWeight: 400 }}>{card.change > 0 ? "+" : ""}{card.change.toFixed(2)}</span>}
    </span>
  );
};

const COLUMNS: ColumnsType<GlobalIndexCard> = [
  {
    title: "名称 / 代码", dataIndex: "name", key: "name", width: 220,
    render: (_: unknown, r) => (
      <Space direction="vertical" size={0}>
        <Typography.Text strong style={{ fontSize: 13 }}>{r.name}</Typography.Text>
        <Typography.Text type="secondary" style={{ fontSize: 11, fontFamily: "monospace" }}>{r.tsCode}</Typography.Text>
      </Space>
    ),
  },
  {
    title: "最新值", key: "price", align: "right", width: 150,
    render: (_: unknown, r) => (
      <Space direction="vertical" size={0} style={{ alignItems: "flex-end" }}>
        <span className="num" style={{ fontWeight: 600 }}>{fmtPrice(r.price)}</span>
        <span style={{ fontSize: 10.5 }}><PriceSourceBadge priceSource={r.priceSource} /></span>
      </Space>
    ),
  },
  { title: "涨跌幅", key: "pct", align: "right", width: 140, render: (_: unknown, r) => <PctText card={r} /> },
  {
    title: "交易时段", dataIndex: "session", key: "session", width: 260,
    render: (session: string, r) => (
      <Space direction="vertical" size={2}>
        <Typography.Text style={{ fontSize: 12 }}>{session}</Typography.Text>
        {MARKET_MARKER[r.market]?.(r)}
      </Space>
    ),
  },
  { title: "时区", dataIndex: "timezone", key: "timezone", width: 150 },
  { title: "币种", dataIndex: "currency", key: "currency", width: 80, render: (c: string) => <Tag>{c}</Tag> },
  { title: "数据源代码", dataIndex: "dataSource", key: "dataSource", width: 150, render: (s: string) => <DataSourceBadge source={s} /> },
];

const PENDING_SOURCES = [
  { title: "大宗商品", count: 29, candidates: "AKShare futures_zh_daily_sina / futures_foreign_* / spot_*（候选，未通过验证）" },
  { title: "外汇市场", count: 5, candidates: "TuShare fx_daily（本仓库客户端未接入）/ AKShare forex_* / currency_boc_sina（候选，未通过验证）" },
];

export default function MarketGlobalPage() {
  const { refetchInterval } = useMarketPolling("global-index");
  const [market, setMarket] = useState("all");
  const { data: indices = [], isLoading, error } = useQuery({
    queryKey: ["market", "global-indices"], queryFn: fetchGlobalIndices, staleTime: 60_000, refetchInterval,
  });

  const groups = useMemo(() => {
    const byMarket = new Map<string, GlobalIndexCard[]>();
    for (const c of indices) {
      const list = byMarket.get(c.market) ?? [];
      list.push(c);
      byMarket.set(c.market, list);
    }
    const keys = [
      ...MARKET_ORDER.filter((m) => byMarket.has(m)),
      ...[...byMarket.keys()].filter((m) => !(MARKET_ORDER as readonly string[]).includes(m)),
    ];
    return keys.map((m) => ({ market: m, items: byMarket.get(m) ?? [] }));
  }, [indices]);

  const visible = market === "all" ? groups : groups.filter((g) => g.market === market);

  return (
    <div className="market-page" data-testid="market-global-page">
      <Breadcrumb items={[{ title: <Link to="/market">行情中心</Link> }, { title: "全球市场" }]} style={{ marginBottom: 12 }} />
      <div className="market-page-head" style={{ marginBottom: 12 }}>
        <Typography.Title level={4} style={{ margin: 0 }}>全球市场与跨市场标的</Typography.Title>
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
          美股 / 港股 / 其他市场指数 · 每条标的带齐「名称 + 数据源代码 + 交易时段 + 时区 + 币种」
        </Typography.Text>
      </div>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col span={24}>
          <Card size="small">
            <Space direction="vertical" size={4} style={{ width: "100%" }}>
              <div className="market-global__filter">
                <Segmented
                  data-testid="market-global-filter" value={market} onChange={(v) => setMarket(String(v))}
                  options={[
                    { label: `全部（${indices.length}）`, value: "all" },
                    ...groups.map((g) => ({ label: `${marketLabel(g.market)}（${g.items.length}）`, value: g.market })),
                  ]}
                />
              </div>
              <Typography.Text type="secondary" style={{ fontSize: 11.5 }}>
                富时中国A50 指数期货（新加坡，T+1 夜盘）<strong>不在 A 股交易时段</strong>交易，已单独标注时段与币种，勿与 A 股混看。
              </Typography.Text>
            </Space>
          </Card>
        </Col>
      </Row>

      {error && <Card size="small"><DegradedNotice reason={`全球指数读取失败：${(error as Error).message}`} /></Card>}

      {!error && !isLoading && indices.length === 0 && (
        <Card size="small" style={{ marginBottom: 16 }}>
          <Typography.Text type="secondary">
            暂无全球标的元数据（接口返回 0 条）。这不是"没有行情"，而是标的登记表为空或读面未就绪——请查 <code>GET /api/v1/market/global-indices</code> 与后端登记表日志。
          </Typography.Text>
        </Card>
      )}

      {visible.map((g) => (
        <Row key={g.market} gutter={[16, 16]} style={{ marginBottom: 16 }}>
          <Col span={24}>
            <SectionCard title={marketLabel(g.market)}>
              <div className="market-global__table-scroll">
                <Table<GlobalIndexCard> rowKey="tsCode" size="small" loading={isLoading} columns={COLUMNS} dataSource={g.items} pagination={false} scroll={{ x: 1100 }} />
              </div>
            </SectionCard>
          </Col>
        </Row>
      ))}

      <Row gutter={[16, 16]}>
        {PENDING_SOURCES.map((p) => (
          <Col key={p.title} xs={24} xl={12}>
            <Card size="small" title={p.title}>
              <Space direction="vertical" size={6}>
                <Space size={6} wrap>
                  <Tag color="default">数据源待接入</Tag>
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>口径数量 {p.count} 个标的</Typography.Text>
                </Space>
                <Typography.Text style={{ fontSize: 12 }}>本轮只做数据源可行性调研，未写适配器、未建表；三态结论见调研附录。</Typography.Text>
                <Typography.Text type="secondary" style={{ fontSize: 11.5 }}>候选源：{p.candidates}</Typography.Text>
                <Typography.Text type="secondary" style={{ fontSize: 11.5 }}>
                  可行性调研（三态结论与验证方法）见仓库文档 docs/design/data-source.md 附.5。<strong>接入前不放任何数值或图表</strong>——本页宁缺勿假。
                </Typography.Text>
              </Space>
            </Card>
          </Col>
        ))}
      </Row>
    </div>
  );
}
