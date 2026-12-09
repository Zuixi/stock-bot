import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Empty, Grid, Pagination, Tag, message } from "antd";
import {
  BankOutlined,
  FileTextOutlined,
  FundOutlined,
  RadarChartOutlined,
  StarFilled,
  ThunderboltOutlined,
} from "@ant-design/icons";
import {
  batchUpdateContentState,
  fetchContentBrief,
  fetchContentFeed,
  updateContentState,
  type ContentFilters,
  type ContentItem,
  type ContentStateStatus,
} from "@/shared/api/content";
import { ChangeText, NumberText, StateWrapper } from "@/shared/ui";
import { ContentCard } from "./ContentCard";
import { ContentCompactTable } from "./ContentCompactTable";
import { ContentInspector } from "./ContentInspector";
import { NewsCommandBar } from "./NewsCommandBar";
import {
  FINE_SUBTYPE_LABEL,
  SOURCE_LABEL,
  formatNewsTime,
  formatRelativeFreshness,
  formatWanAmount,
  formatYuanAmount,
  primaryStock,
  resolveRatingChange,
} from "./newsMeta";

export function NewsBriefingView() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const screens = Grid.useBreakpoint();
  const isWide = Boolean(screens.xl);

  const [watchOnly, setWatchOnly] = useState(false);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [highOnly, setHighOnly] = useState(false);
  const [windowRange, setWindowRange] = useState<"1d" | "3d" | "7d" | "30d" | "all">("7d");
  const [sortMode, setSortMode] = useState<"priority" | "published_at">("priority");
  const [viewMode, setViewMode] = useState<"feed" | "table">("feed");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [selectedItem, setSelectedItem] = useState<ContentItem | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedQ(searchInput.trim());
      setPage(1);
    }, 240);
    return () => window.clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    setPage(1);
  }, [watchOnly, unreadOnly, highOnly, windowRange, sortMode]);

  const briefQuery = useQuery({
    queryKey: ["content-brief"],
    queryFn: fetchContentBrief,
    staleTime: 60_000,
  });

  const filters = useMemo<ContentFilters>(
    () => ({
      watchlist_only: watchOnly || undefined,
      status: unreadOnly ? "new" : undefined,
      impact: highOnly ? "high" : undefined,
      window: windowRange === "all" ? undefined : windowRange,
      q: debouncedQ || undefined,
      sort: sortMode,
      limit: pageSize,
      offset: (page - 1) * pageSize,
    }),
    [watchOnly, unreadOnly, highOnly, windowRange, debouncedQ, sortMode, page]
  );

  const feedQuery = useQuery({
    queryKey: ["content-feed", "brief", filters],
    queryFn: () => fetchContentFeed(filters),
    placeholderData: keepPreviousData,
  });

  const feedItems = feedQuery.data?.items ?? [];
  const total = feedQuery.data?.total ?? 0;

  useEffect(() => {
    if (!selectedItem && feedItems.length > 0) {
      setSelectedItem(feedItems[0]);
    }
  }, [feedItems, selectedItem]);

  const stateMutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: ContentStateStatus }) => updateContentState(id, status),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["content-feed"] });
      void queryClient.invalidateQueries({ queryKey: ["content-brief"] });
      void queryClient.invalidateQueries({ queryKey: ["content-nav-summary"] });
    },
    onError: (err: Error) => message.error(err.message || "状态更新失败"),
  });

  const batchMutation = useMutation({
    mutationFn: (ids: number[]) => batchUpdateContentState(ids, "read"),
    onSuccess: (res) => {
      message.success(`已将 ${res.updated} 条标为已读`);
      void queryClient.invalidateQueries({ queryKey: ["content-feed"] });
      void queryClient.invalidateQueries({ queryKey: ["content-brief"] });
      void queryClient.invalidateQueries({ queryKey: ["content-nav-summary"] });
    },
    onError: (err: Error) => message.error(err.message || "批量操作失败"),
  });

  const pickItem = (item: ContentItem) => {
    setSelectedItem(item);
    if (!isWide) setDrawerOpen(true);
  };

  const brief = briefQuery.data;
  const kpis = brief?.kpis;
  const unreadIds = feedItems.filter((i) => !i.user_state || i.user_state === "new").map((i) => i.id);

  return (
    <div className="nw-shell">
      <div className="nw-header">
        <div className="nw-header__title-group">
          <h1 className="nw-header__title">
            <ThunderboltOutlined style={{ color: "var(--accent)" }} />
            今日要闻台 · 投研资讯中心
          </h1>
          <p className="nw-header__subtitle">
            权威分层（法定信披 &gt; 官方政策 &gt; 有效研报 &gt; 市场资金），只存原文链接与确定性结构化字段，全链路可溯源。
          </p>
        </div>
        <div className="nw-freshness">
          {(brief?.sources ?? []).map((s) => (
            <span className="nw-freshness__pill" key={`${s.source_name}-${s.content_type}`}>
              <span className="nw-freshness__dot" />
              <span>{SOURCE_LABEL[s.source_name] ?? s.source_name}</span>
              <span className="num">{formatRelativeFreshness(s.latest_published_at)}</span>
            </span>
          ))}
        </div>
      </div>

      <StateWrapper loading={briefQuery.isLoading} error={briefQuery.error ?? null} empty={false} onRetry={() => void briefQuery.refetch()}>
        {kpis && (
          <div className="nw-kpis">
            <button type="button" className="nw-kpi" onClick={() => setWatchOnly((v) => !v)}>
              <span className="nw-kpi__label">
                <span>自选股命中</span>
                <StarFilled style={{ color: "var(--sent-extreme-hot)" }} />
              </span>
              <span className="nw-kpi__value num">{kpis.watchlist_hits}</span>
              <span className="nw-kpi__sub">点击一键筛选自选相关资讯</span>
            </button>
            <button type="button" className="nw-kpi" onClick={() => navigate("/news/announcements")}>
              <span className="nw-kpi__label">
                <span>法定重磅公告</span>
                <FileTextOutlined style={{ color: "var(--accent)" }} />
              </span>
              <span className="nw-kpi__value num">{kpis.announcement_high_count}</span>
              <span className="nw-kpi__sub">定期报告 · 业绩预告 · 监管问询</span>
            </button>
            <button type="button" className="nw-kpi" onClick={() => navigate("/news/research")}>
              <span className="nw-kpi__label">
                <span>卖方研究报告</span>
                <FundOutlined style={{ color: "var(--sent-extreme-cold)" }} />
              </span>
              <span className="nw-kpi__value num">{kpis.effective_report_count}</span>
              <span className="nw-kpi__sub">结构化评级 · 目标价空间 · 盈利预测</span>
            </button>
            <button type="button" className="nw-kpi" onClick={() => navigate("/news/dragon-tiger")}>
              <span className="nw-kpi__label">
                <span>资金异动看板</span>
                <RadarChartOutlined style={{ color: "var(--up)" }} />
              </span>
              <span className="nw-kpi__value num">
                {kpis.dragon_tiger_count} / {kpis.block_trade_count}
              </span>
              <span className="nw-kpi__sub">最新龙虎榜上榜 / 大宗交易标的数</span>
            </button>
          </div>
        )}

        {brief && brief.watchlist_items.length > 0 && (
          <section className="nw-watch-banner">
            <div className="nw-brief-card__head">
              <span className="nw-brief-card__title">
                <StarFilled style={{ color: "var(--sent-extreme-hot)" }} />
                自选雷达 · 优先关注
              </span>
              <button
                type="button"
                className="nw-chip-btn nw-chip-btn--watch"
                onClick={() => setWatchOnly(true)}
              >
                在下方仅看自选 ›
              </button>
            </div>
            <div className="nw-watch-banner__grid">
              {brief.watchlist_items.slice(0, 6).map((item) => {
                const s = primaryStock(item);
                return (
                  <div className="nw-watch-mini" key={item.id} onClick={() => pickItem(item)}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11.5 }}>
                      {s && <strong>{s.name || s.symbol}</strong>}
                      {item.stock_quote?.pct_chg != null && <ChangeText value={item.stock_quote.pct_chg} />}
                      <span className="nw-muted num" style={{ marginLeft: "auto" }}>
                        {formatNewsTime(item.published_at).slice(5)}
                      </span>
                    </div>
                    <div style={{ fontSize: 12.5, fontWeight: 500, lineHeight: 1.4 }}>{item.title}</div>
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {brief && (
          <div className="nw-brief-grid">
            <section className="nw-brief-card">
              <div className="nw-brief-card__head">
                <span className="nw-brief-card__title">
                  <FileTextOutlined style={{ color: "var(--accent)" }} />
                  上市公司重磅公告
                </span>
                <Link className="nw-brief-card__link" to="/news/announcements">查看全部 ›</Link>
              </div>
              <ul className="nw-brief-list">
                {brief.announcement_highlights.slice(0, 5).map((item) => {
                  const s = primaryStock(item);
                  return (
                    <li className="nw-brief-item" key={item.id} onClick={() => pickItem(item)}>
                      <div className="nw-brief-item__top">
                        <Tag bordered={false} color="blue" style={{ marginInlineEnd: 0, fontSize: 11 }}>
                          {FINE_SUBTYPE_LABEL[item.fine_subtype ?? ""] ?? "公告"}
                        </Tag>
                        {s && <strong>{s.name || s.symbol}</strong>}
                        {item.stock_quote?.pct_chg != null && <ChangeText value={item.stock_quote.pct_chg} />}
                        <span className="num" style={{ marginLeft: "auto" }}>{formatNewsTime(item.published_at).slice(5)}</span>
                      </div>
                      <span className="nw-brief-item__title">{item.title}</span>
                    </li>
                  );
                })}
              </ul>
            </section>

            <section className="nw-brief-card">
              <div className="nw-brief-card__head">
                <span className="nw-brief-card__title">
                  <FundOutlined style={{ color: "var(--sent-extreme-cold)" }} />
                  卖方有效研报精选
                </span>
                <Link className="nw-brief-card__link" to="/news/research">查看全部 ›</Link>
              </div>
              <ul className="nw-brief-list">
                {brief.report_highlights.slice(0, 5).map((item) => {
                  const s = primaryStock(item);
                  const rc = resolveRatingChange(item);
                  const tp = item.metrics.find((m) => m.metric_key === "target_price")?.value;
                  return (
                    <li className="nw-brief-item" key={item.id} onClick={() => pickItem(item)}>
                      <div className="nw-brief-item__top">
                        <span>{item.publisher}</span>
                        {s && <strong>{s.name || s.symbol}</strong>}
                        {rc && (
                          <Tag
                            bordered={false}
                            color={rc.tone === "up" ? "error" : rc.tone === "down" ? "success" : "blue"}
                            style={{ marginInlineEnd: 0, fontSize: 11 }}
                          >
                            {rc.text}
                          </Tag>
                        )}
                        {tp != null && (
                          <span className="num">
                            目标 <NumberText value={tp} />
                          </span>
                        )}
                        <span className="num" style={{ marginLeft: "auto" }}>{formatNewsTime(item.published_at).slice(5)}</span>
                      </div>
                      <span className="nw-brief-item__title">{item.title}</span>
                    </li>
                  );
                })}
              </ul>
            </section>

            <section className="nw-brief-card">
              <div className="nw-brief-card__head">
                <span className="nw-brief-card__title">
                  <RadarChartOutlined style={{ color: "var(--up)" }} />
                  龙虎榜净买 Top 5
                </span>
                <Link className="nw-brief-card__link" to="/news/dragon-tiger">进龙虎榜看板 ›</Link>
              </div>
              {brief.dragon_tiger_top.length > 0 ? (
                <table className="nw-mini-table">
                  <tbody>
                    {brief.dragon_tiger_top.map((r, i) => (
                      <tr key={`${r.symbol}-${i}`}>
                        <td>
                          <Link to={`/company/${r.symbol}`} style={{ fontWeight: 600, color: "var(--text-primary)" }}>
                            {r.name || r.symbol}
                          </Link>
                          <span className="num nw-muted" style={{ marginLeft: 5, fontSize: 11 }}>{r.symbol}</span>
                        </td>
                        <td className="nw-mini-table__right">
                          {r.pct_change != null ? <ChangeText value={r.pct_change} /> : "—"}
                        </td>
                        <td className="nw-mini-table__right num" style={{ fontWeight: 600 }}>
                          <span className={(r.net_amount ?? 0) >= 0 ? "nw-up" : "nw-down"}>
                            {formatYuanAmount(r.net_amount)}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无最新龙虎榜记录" />
              )}
            </section>

            <section className="nw-brief-card">
              <div className="nw-brief-card__head">
                <span className="nw-brief-card__title">
                  <BankOutlined style={{ color: "var(--sent-extreme-hot)" }} />
                  大宗交易大额 Top 5 &amp; 政策状态
                </span>
                <Link className="nw-brief-card__link" to="/news/block-trades">进大宗交易看板 ›</Link>
              </div>
              {brief.block_trade_top.length > 0 ? (
                <table className="nw-mini-table">
                  <tbody>
                    {brief.block_trade_top.map((r) => (
                      <tr key={r.symbol}>
                        <td>
                          <Link to={`/company/${r.symbol}`} style={{ fontWeight: 600, color: "var(--text-primary)" }}>
                            {r.name || r.symbol}
                          </Link>
                          <span className="num nw-muted" style={{ marginLeft: 5, fontSize: 11 }}>{r.deal_count}笔</span>
                          {r.inst_buyer && (
                            <Tag color="blue" bordered={false} style={{ marginLeft: 5, marginInlineEnd: 0, fontSize: 10.5 }}>机构接盘</Tag>
                          )}
                        </td>
                        <td className="nw-mini-table__right">
                          {r.discount_pct != null ? <ChangeText value={r.discount_pct} /> : <span className="nw-muted">—</span>}
                        </td>
                        <td className="nw-mini-table__right num" style={{ fontWeight: 600 }}>
                          {formatWanAmount(r.amount)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无最新大宗交易记录" />
              )}
            </section>
          </div>
        )}
      </StateWrapper>

      {/* Unified authority-weighted feed below Briefing */}
      <NewsCommandBar
        activeSub=""
        onSubChange={() => undefined}
        watchOnly={watchOnly}
        onWatchOnlyChange={setWatchOnly}
        watchCount={kpis?.watchlist_hits}
        unreadOnly={unreadOnly}
        onUnreadOnlyChange={setUnreadOnly}
        highOnly={highOnly}
        onHighOnlyChange={setHighOnly}
        windowRange={windowRange}
        onWindowChange={setWindowRange}
        sortMode={sortMode}
        onSortChange={setSortMode}
        viewMode={viewMode}
        onViewModeChange={setViewMode}
        searchValue={searchInput}
        onSearchChange={setSearchInput}
        onMarkPageRead={() => unreadIds.length && batchMutation.mutate(unreadIds)}
        markingRead={batchMutation.isPending}
        canMarkPageRead={unreadIds.length > 0}
      />

      <StateWrapper loading={feedQuery.isLoading && !feedQuery.data} error={feedQuery.error ?? null} empty={feedItems.length === 0} emptyText="当前筛选条件下暂无综合资讯" onRetry={() => void feedQuery.refetch()}>
        <div className={isWide ? "nw-split" : "nw-split nw-split--single"}>
          <div className="nw-feed-col">
            {viewMode === "table" ? (
              <ContentCompactTable
                items={feedItems}
                mode="mixed"
                selectedId={selectedItem?.id}
                onSelect={pickItem}
              />
            ) : (
              <ul className="nw-card-list">
                {feedItems.map((item) => (
                  <ContentCard
                    key={item.id}
                    item={item}
                    selected={item.id === selectedItem?.id}
                    pending={stateMutation.isPending && stateMutation.variables?.id === item.id}
                    onSelect={pickItem}
                    onUpdateState={(id, status) => stateMutation.mutate({ id, status })}
                  />
                ))}
              </ul>
            )}
            <div className="nw-pagination">
              <span className="nw-muted num" style={{ fontSize: 12 }}>
                综合权威流共 {total} 条
              </span>
              <Pagination
                size="small"
                current={page}
                pageSize={pageSize}
                total={total}
                showSizeChanger={false}
                onChange={setPage}
              />
            </div>
          </div>

          {isWide ? (
            <ContentInspector item={selectedItem} />
          ) : (
            <ContentInspector
              item={selectedItem}
              drawerMode
              drawerOpen={drawerOpen}
              onCloseDrawer={() => setDrawerOpen(false)}
            />
          )}
        </div>
      </StateWrapper>
    </div>
  );
}
