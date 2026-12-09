import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Alert, Button, Empty, Input, Segmented, Select, Space, Table, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { RadarChartOutlined, ReloadOutlined, SearchOutlined, StarFilled } from "@ant-design/icons";
import { fetchNewsDragonTiger, type NewsDragonTigerRow } from "@/shared/api/content";
import { ChangeText, NumberText } from "@/shared/ui";
import { formatYuanAmount } from "./newsMeta";

export function NewsDragonTigerView() {
  const [selectedDate, setSelectedDate] = useState<string | undefined>(undefined);
  const [watchOnly, setWatchOnly] = useState(false);
  const [direction, setDirection] = useState<"all" | "net_buy" | "net_sell">("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedSearch(searchInput.trim()), 220);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  const query = useQuery({
    queryKey: ["news-dragon-tiger", selectedDate, watchOnly, direction, debouncedSearch],
    queryFn: () =>
      fetchNewsDragonTiger({
        date: selectedDate,
        watchlist_only: watchOnly || undefined,
        direction,
        q: debouncedSearch || undefined,
      }),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });

  const board = query.data;
  const summary = board?.summary;

  const columns: ColumnsType<NewsDragonTigerRow> = [
    {
      title: "标的",
      key: "stock",
      width: 170,
      render: (_, r) => (
        <Space direction="vertical" size={0}>
          <Space size={5}>
            {r.in_watchlist && <StarFilled style={{ color: "var(--sent-extreme-hot)", fontSize: 11 }} />}
            <Link to={`/company/${r.symbol}`} style={{ fontWeight: 600 }}>
              {r.name || r.symbol}
            </Link>
          </Space>
          <span className="num nw-muted" style={{ fontSize: 11.5 }}>
            {r.symbol}{r.industry ? ` · ${r.industry}` : ""}
          </span>
        </Space>
      ),
    },
    {
      title: "收盘 / 涨跌",
      key: "quote",
      width: 120,
      align: "right",
      sorter: (a, b) => (a.pct_change ?? -999) - (b.pct_change ?? -999),
      render: (_, r) => (
        <Space direction="vertical" size={0} align="end">
          <NumberText value={r.close} />
          <ChangeText value={r.pct_change} />
        </Space>
      ),
    },
    {
      title: "龙虎榜净买额",
      key: "net_amount",
      width: 130,
      align: "right",
      defaultSortOrder: "descend",
      sorter: (a, b) => (a.net_amount ?? -1e18) - (b.net_amount ?? -1e18),
      render: (_, r) => (
        <span className={`num ${(r.net_amount ?? 0) >= 0 ? "nw-up" : "nw-down"}`} style={{ fontWeight: 700 }}>
          {formatYuanAmount(r.net_amount)}
        </span>
      ),
    },
    {
      title: "买方 / 卖方总额",
      key: "l_bs",
      width: 150,
      align: "right",
      render: (_, r) => (
        <Space direction="vertical" size={0} align="end" style={{ fontSize: 11.5 }}>
          <span className="num nw-up">买 {formatYuanAmount(r.l_buy)}</span>
          <span className="num nw-down">卖 {formatYuanAmount(r.l_sell)}</span>
        </Space>
      ),
    },
    {
      title: "净买占成交 / 换手",
      key: "rates",
      width: 135,
      align: "right",
      render: (_, r) => (
        <Space direction="vertical" size={0} align="end" style={{ fontSize: 11.5 }}>
          <span className="num">{r.net_rate != null ? <><NumberText value={r.net_rate} />%</> : "—"}</span>
          <span className="num nw-muted">换手 {r.turnover_rate != null ? <><NumberText value={r.turnover_rate} />%</> : "—"}</span>
        </Space>
      ),
    },
    {
      title: "上榜原因",
      dataIndex: "reason",
      key: "reason",
      render: (reason: string) => <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>{reason}</span>,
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
            <RadarChartOutlined style={{ color: "var(--up)" }} />
            市场资讯 · 龙虎榜资金看板
          </h1>
          <p className="nw-header__subtitle">
            结构化展示每日交易所龙虎榜买卖净额、成交占比与近 3 日公告/研报交叉印证（数据截至 {board?.trade_date ?? "—"}）。
          </p>
        </div>
      </div>

      <div className="nw-kpis">
        <div className="nw-kpi" style={{ cursor: "default" }}>
          <span className="nw-kpi__label">上榜条目 / 标的</span>
          <span className="nw-kpi__value num">
            {summary ? `${summary.total_count} / ${summary.stock_count}` : "—"}
          </span>
          <span className="nw-kpi__sub">交易日 {board?.trade_date ?? "—"}</span>
        </div>
        <div className="nw-kpi" style={{ cursor: "default" }}>
          <span className="nw-kpi__label">净买入上榜数</span>
          <span className="nw-kpi__value num nw-up">{summary ? summary.net_buy_count : "—"}</span>
          <span className="nw-kpi__sub">买方力量占优条目</span>
        </div>
        <div className="nw-kpi" style={{ cursor: "default" }}>
          <span className="nw-kpi__label">合计龙虎榜净额</span>
          <span className={`nw-kpi__value num ${(summary?.total_net_amount ?? 0) >= 0 ? "nw-up" : "nw-down"}`}>
            {summary ? formatYuanAmount(summary.total_net_amount) : "—"}
          </span>
          <span className="nw-kpi__sub">当前筛选范围内净流向</span>
        </div>
        <button type="button" className="nw-kpi" onClick={() => setWatchOnly((v) => !v)}>
          <span className="nw-kpi__label">
            <span>自选命中</span>
            <StarFilled style={{ color: "var(--sent-extreme-hot)" }} />
          </span>
          <span className="nw-kpi__value num">{summary ? summary.watchlist_hits : "—"}</span>
          <span className="nw-kpi__sub">点击切换「仅看自选」</span>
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
              value={direction}
              onChange={(v) => setDirection(v as "all" | "net_buy" | "net_sell")}
              options={[
                { label: "全部", value: "all" },
                { label: "仅净买入", value: "net_buy" },
                { label: "仅净卖出", value: "net_sell" },
              ]}
            />
            <Input
              size="small"
              allowClear
              prefix={<SearchOutlined style={{ color: "var(--text-secondary)" }} />}
              placeholder="搜股票/代码/上榜原因"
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
          message="龙虎榜数据加载失败"
          description={query.error.message}
          action={
            <Button size="small" icon={<ReloadOutlined />} onClick={() => void query.refetch()}>
              重试
            </Button>
          }
        />
      )}

      <div className="nw-board-table">
        <Table<NewsDragonTigerRow>
          rowKey={(r) => `${r.ts_code}-${r.reason}`}
          size="small"
          loading={query.isFetching}
          columns={columns}
          dataSource={board?.items ?? []}
          locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="该筛选条件下暂无龙虎榜记录" /> }}
          pagination={{ pageSize: 25, showSizeChanger: false }}
          scroll={{ x: 960 }}
        />
      </div>
    </div>
  );
}
