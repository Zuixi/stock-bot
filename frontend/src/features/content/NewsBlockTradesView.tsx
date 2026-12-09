import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Alert, Button, Empty, Input, Segmented, Select, Space, Table, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { BankOutlined, ReloadOutlined, SearchOutlined, StarFilled } from "@ant-design/icons";
import { fetchNewsBlockTrades, type NewsBlockTradeDeal, type NewsBlockTradeRow } from "@/shared/api/content";
import { ChangeText, NumberText } from "@/shared/ui";
import { formatWanAmount } from "./newsMeta";

export function NewsBlockTradesView() {
  const [selectedDate, setSelectedDate] = useState<string | undefined>(undefined);
  const [watchOnly, setWatchOnly] = useState(false);
  const [signal, setSignal] = useState<"all" | "high_discount" | "premium" | "inst_buyer">("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedSearch(searchInput.trim()), 220);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  const query = useQuery({
    queryKey: ["news-block-trades", selectedDate, watchOnly, signal, debouncedSearch],
    queryFn: () =>
      fetchNewsBlockTrades({
        date: selectedDate,
        watchlist_only: watchOnly || undefined,
        signal,
        q: debouncedSearch || undefined,
      }),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });

  const board = query.data;
  const summary = board?.summary;

  const dealColumns: ColumnsType<NewsBlockTradeDeal> = [
    { title: "成交价", dataIndex: "price", key: "price", width: 90, align: "right", render: (v: number | null) => <NumberText value={v} /> },
    { title: "折溢价率", dataIndex: "discount_pct", key: "disc", width: 100, align: "right", render: (v: number | null) => <ChangeText value={v} /> },
    { title: "成交量(万股)", dataIndex: "volume", key: "vol", width: 110, align: "right", render: (v: number | null) => <NumberText value={v} /> },
    { title: "成交额", dataIndex: "amount", key: "amt", width: 110, align: "right", render: (v: number | null) => <span className="num">{formatWanAmount(v)}</span> },
    {
      title: "买方营业部",
      dataIndex: "buyer",
      key: "buyer",
      render: (b: string | null, d) => (
        <Space size={4}>
          {d.inst_buyer && <Tag color="blue" bordered={false} style={{ marginInlineEnd: 0, fontSize: 10.5 }}>机构</Tag>}
          <span>{b || "—"}</span>
        </Space>
      ),
    },
    { title: "卖方营业部", dataIndex: "seller", key: "seller", render: (s: string | null) => <span className="nw-muted">{s || "—"}</span> },
  ];

  const columns: ColumnsType<NewsBlockTradeRow> = [
    {
      title: "标的（同日聚合）",
      key: "stock",
      width: 190,
      render: (_, r) => (
        <Space direction="vertical" size={0}>
          <Space size={5}>
            {r.in_watchlist && <StarFilled style={{ color: "var(--sent-extreme-hot)", fontSize: 11 }} />}
            <Link to={`/company/${r.symbol}`} style={{ fontWeight: 600 }}>
              {r.name || r.symbol}
            </Link>
            <Tag bordered={false} style={{ marginInlineEnd: 0, fontSize: 10.5 }}>{r.deal_count} 笔</Tag>
          </Space>
          <span className="num nw-muted" style={{ fontSize: 11.5 }}>
            {r.symbol}{r.industry ? ` · ${r.industry}` : ""}
          </span>
        </Space>
      ),
    },
    {
      title: "均价 / 收盘",
      key: "price",
      width: 120,
      align: "right",
      render: (_, r) => (
        <Space direction="vertical" size={0} align="end">
          <NumberText value={r.avg_price} />
          <span className="num nw-muted" style={{ fontSize: 11.5 }}>
            收 {r.close != null ? <NumberText value={r.close} /> : "—"}
          </span>
        </Space>
      ),
    },
    {
      title: "折溢价率",
      key: "discount_pct",
      width: 110,
      align: "right",
      sorter: (a, b) => (a.discount_pct ?? -999) - (b.discount_pct ?? -999),
      render: (_, r) => <ChangeText value={r.discount_pct} />,
    },
    {
      title: "合计成交额",
      key: "total_amount",
      width: 125,
      align: "right",
      defaultSortOrder: "descend",
      sorter: (a, b) => (a.total_amount ?? 0) - (b.total_amount ?? 0),
      render: (_, r) => <span className="num" style={{ fontWeight: 700 }}>{formatWanAmount(r.total_amount)}</span>,
    },
    {
      title: "合计成交量",
      key: "total_volume",
      width: 115,
      align: "right",
      render: (_, r) => <span className="num">{r.total_volume != null ? <><NumberText value={r.total_volume} /> 万股</> : "—"}</span>,
    },
    {
      title: "信号判别",
      key: "signal",
      width: 140,
      render: (_, r) => (
        <Space size={4} wrap>
          <Tag
            bordered={false}
            color={
              r.signal_tag === "高折价预警"
                ? "warning"
                : r.signal_tag === "溢价成交"
                  ? "error"
                  : r.signal_tag === "机构接盘"
                    ? "blue"
                    : "default"
            }
            style={{ marginInlineEnd: 0 }}
          >
            {r.signal_tag}
          </Tag>
          {r.inst_buyer && r.signal_tag !== "机构接盘" && (
            <Tag color="blue" bordered={false} style={{ marginInlineEnd: 0, fontSize: 10.5 }}>机构买</Tag>
          )}
        </Space>
      ),
    },
    {
      title: "资讯联动",
      key: "related",
      width: 110,
      align: "center",
      render: (_, r) =>
        r.related_content_count > 0 ? (
          <Link to={`/news/announcements?symbol=${encodeURIComponent(r.symbol)}`}>
            <Tag color="blue" bordered={false} style={{ marginInlineEnd: 0 }}>
              近3日 {r.related_content_count} 条
            </Tag>
          </Link>
        ) : (
          <span className="nw-muted" style={{ fontSize: 11.5 }}>—</span>
        ),
    },
  ];

  return (
    <div className="nw-shell">
      <div className="nw-header">
        <div className="nw-header__title-group">
          <h1 className="nw-header__title">
            <BankOutlined style={{ color: "var(--sent-extreme-hot)" }} />
            市场资讯 · 大宗交易折溢价看板
          </h1>
          <p className="nw-header__subtitle">
            同日多笔自动按股票聚合、自动对照收盘价计算折溢价率，并标注机构专用席位接盘与高折价（≤-8%）减持预警（交易日 {board?.trade_date ?? "—"}）。
          </p>
        </div>
      </div>

      <div className="nw-kpis">
        <div className="nw-kpi" style={{ cursor: "default" }}>
          <span className="nw-kpi__label">大宗成交总额</span>
          <span className="nw-kpi__value num">{summary ? formatWanAmount(summary.total_amount) : "—"}</span>
          <span className="nw-kpi__sub">
            {summary ? `${summary.stock_count} 只标的 · ${summary.deal_count} 笔成交` : "加载交易日汇总中"}
          </span>
        </div>
        <div className="nw-kpi" style={{ cursor: "default" }}>
          <span className="nw-kpi__label">平均折溢价率</span>
          <span className="nw-kpi__value num">
            {summary?.avg_discount_pct != null ? <ChangeText value={summary.avg_discount_pct} /> : "—"}
          </span>
          <span className="nw-kpi__sub">对照当日收盘价加权估算</span>
        </div>
        <button type="button" className="nw-kpi" onClick={() => setSignal((s) => (s === "inst_buyer" ? "all" : "inst_buyer"))}>
          <span className="nw-kpi__label">机构专用席位接盘</span>
          <span className="nw-kpi__value num nw-accent">{summary ? formatWanAmount(summary.inst_buy_amount) : "—"}</span>
          <span className="nw-kpi__sub">点击筛选机构接盘标的</span>
        </button>
        <button type="button" className="nw-kpi" onClick={() => setSignal((s) => (s === "high_discount" ? "all" : "high_discount"))}>
          <span className="nw-kpi__label">高折价（≤-8%）预警</span>
          <span className="nw-kpi__value num nw-up">{summary ? `${summary.high_discount_count} 只` : "—"}</span>
          <span className="nw-kpi__sub">点击排查大幅折价减持风险</span>
        </button>
      </div>

      <div className="nw-cmd">
        <div className="nw-cmd__row">
          <div className="nw-cmd__group">
            <Select
              size="small"
              style={{ width: 136 }}
              value={selectedDate ?? board?.trade_date ?? undefined}
              placeholder="选择交易日"
              onChange={(v) => setSelectedDate(v)}
              options={(board?.available_dates ?? []).map((d) => ({ label: d, value: d }))}
            />
            <button
              type="button"
              className={`nw-chip-btn nw-chip-btn--watch ${watchOnly ? "nw-chip-btn--active" : ""}`}
              onClick={() => setWatchOnly((v) => !v)}
            >
              <StarFilled />
              <span>仅看自选</span>
            </button>
            <Segmented
              size="small"
              value={signal}
              onChange={(v) => setSignal(v as "all" | "high_discount" | "premium" | "inst_buyer")}
              options={[
                { label: "全部", value: "all" },
                { label: "机构接盘", value: "inst_buyer" },
                { label: "高折价预警", value: "high_discount" },
                { label: "溢价成交", value: "premium" },
              ]}
            />
            <Input
              size="small"
              allowClear
              prefix={<SearchOutlined style={{ color: "var(--text-secondary)" }} />}
              placeholder="搜股票/代码/买卖席位"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              style={{ width: 210 }}
            />
          </div>
        </div>
      </div>

      {query.error && (
        <Alert
          type="error"
          showIcon
          message="大宗交易数据加载失败"
          description={query.error.message}
          action={
            <Button size="small" icon={<ReloadOutlined />} onClick={() => void query.refetch()}>
              重试
            </Button>
          }
        />
      )}

      <div className="nw-board-table">
        <Table<NewsBlockTradeRow>
          rowKey="ts_code"
          size="small"
          loading={query.isFetching}
          columns={columns}
          dataSource={board?.items ?? []}
          locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="该筛选条件下暂无大宗交易记录" /> }}
          pagination={{ pageSize: 25, showSizeChanger: false }}
          scroll={{ x: 960 }}
          expandable={{
            expandedRowRender: (record) => (
              <Table<NewsBlockTradeDeal>
                rowKey={(_, i) => `${record.ts_code}-${i}`}
                size="small"
                columns={dealColumns}
                dataSource={record.deals}
                pagination={false}
              />
            ),
          }}
        />
      </div>
    </div>
  );
}
