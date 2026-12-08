import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Empty, Grid, Pagination, message } from "antd";
import {
  batchUpdateContentState,
  fetchContentFeed,
  updateContentState,
  type ContentFilters,
  type ContentItem,
  type ContentStateStatus,
  type SourceFreshness,
} from "@/shared/api/content";
import { StateWrapper } from "@/shared/ui";
import { ContentCard } from "./ContentCard";
import { ContentCompactTable } from "./ContentCompactTable";
import { ContentInspector } from "./ContentInspector";
import { NewsCommandBar } from "./NewsCommandBar";
import { CHANNEL_SUBTYPES, SOURCE_LABEL, formatRelativeFreshness } from "./newsMeta";

export interface NewsFeedWorkspaceProps {
  channel: "announcements" | "policy" | "research" | "flash" | "all";
  title: string;
  subtitle: string;
  watchCount?: number;
  sources?: SourceFreshness[];
  unwiredHint?: string;
}

const CHANNEL_CONTENT_TYPE: Record<NewsFeedWorkspaceProps["channel"], string | undefined> = {
  announcements: "announcement",
  policy: "policy",
  research: "report",
  flash: "news",
  all: undefined,
};

export function NewsFeedWorkspace({
  channel,
  title,
  subtitle,
  watchCount,
  sources = [],
  unwiredHint,
}: NewsFeedWorkspaceProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const screens = Grid.useBreakpoint();
  const isWide = Boolean(screens.xl);

  const activeSub = searchParams.get("sub") ?? "";
  const urlSymbol = searchParams.get("symbol") ?? "";
  const urlStatus = searchParams.get("status") ?? "";
  const urlScope = searchParams.get("scope") ?? "";

  const [watchOnly, setWatchOnly] = useState(urlScope === "watchlist" || searchParams.get("watch") === "1");
  const [unreadOnly, setUnreadOnly] = useState(urlStatus === "new");
  const [highOnly, setHighOnly] = useState(searchParams.get("impact") === "high");
  const [windowRange, setWindowRange] = useState<"1d" | "3d" | "7d" | "30d" | "all">("30d");
  const [sortMode, setSortMode] = useState<"priority" | "published_at">(channel === "all" ? "priority" : "published_at");
  const [viewMode, setViewMode] = useState<"feed" | "table">("feed");
  const [searchInput, setSearchInput] = useState(urlSymbol || (searchParams.get("q") ?? ""));
  const [debouncedQ, setDebouncedQ] = useState(searchInput);
  const [includeIneffective, setIncludeIneffective] = useState(false);
  const [page, setPage] = useState(1);
  const pageSize = 25;

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    setWatchOnly(urlScope === "watchlist" || searchParams.get("watch") === "1");
    setUnreadOnly(urlStatus === "new");
    if (urlSymbol) setSearchInput(urlSymbol);
  }, [urlScope, urlStatus, urlSymbol, searchParams]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQ(searchInput.trim());
      setPage(1);
    }, 240);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    setPage(1);
  }, [channel, activeSub, watchOnly, unreadOnly, highOnly, windowRange, sortMode, includeIneffective]);

  const effectiveStatus = unreadOnly
    ? "new"
    : urlStatus && ["processed", "archived", "read", "ignored"].includes(urlStatus)
      ? urlStatus
      : undefined;

  const filters = useMemo<ContentFilters>(() => {
    const baseType = CHANNEL_CONTENT_TYPE[channel];
    const resolvedType =
      channel === "research" && (activeSub === "association" || activeSub === "third_party")
        ? undefined
        : baseType;
    return {
      content_type: resolvedType,
      subtype: activeSub || undefined,
      watchlist_only: watchOnly || undefined,
      status: effectiveStatus,
      impact: highOnly ? "high" : undefined,
      window: windowRange === "all" ? undefined : windowRange,
      q: debouncedQ || undefined,
      sort: sortMode,
      include_ineffective: channel === "research" && includeIneffective ? true : undefined,
      limit: pageSize,
      offset: (page - 1) * pageSize,
    };
  }, [channel, activeSub, watchOnly, effectiveStatus, highOnly, windowRange, debouncedQ, sortMode, includeIneffective, page]);

  const feedQuery = useQuery({
    queryKey: ["content-feed", channel, filters],
    queryFn: () => fetchContentFeed(filters),
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey?.[1] === channel ? prev : undefined),
  });

  const items = feedQuery.data?.items ?? [];
  const total = feedQuery.data?.total ?? 0;

  useEffect(() => {
    if (!items.length) {
      setSelectedId(null);
      return;
    }
    if (selectedId == null || !items.some((x) => x.id === selectedId)) {
      setSelectedId(items[0].id);
    }
  }, [items, selectedId]);

  const selectedItem = useMemo(
    () => items.find((i) => i.id === selectedId) ?? null,
    [items, selectedId]
  );

  const stateMutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: ContentStateStatus }) => updateContentState(id, status),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["content-feed"] });
      void queryClient.invalidateQueries({ queryKey: ["content-nav-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["content-brief"] });
    },
    onError: (err: Error) => message.error(err.message || "状态更新失败"),
  });

  const batchMutation = useMutation({
    mutationFn: (ids: number[]) => batchUpdateContentState(ids, "read"),
    onSuccess: (res) => {
      message.success(`已将 ${res.updated} 条资讯标为已读`);
      void queryClient.invalidateQueries({ queryKey: ["content-feed"] });
      void queryClient.invalidateQueries({ queryKey: ["content-nav-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["content-brief"] });
    },
    onError: (err: Error) => message.error(err.message || "批量更新失败"),
  });

  // Keyboard navigation: J/K next/prev, R mark read, O open original URL
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
        return;
      }
      if (!items.length) return;
      const idx = items.findIndex((i) => i.id === selectedId);
      if (e.key === "j" || e.key === "J") {
        const next = items[Math.min(items.length - 1, Math.max(0, idx + 1))];
        if (next) setSelectedId(next.id);
      } else if (e.key === "k" || e.key === "K") {
        const prev = items[Math.max(0, idx - 1)];
        if (prev) setSelectedId(prev.id);
      } else if ((e.key === "r" || e.key === "R") && selectedItem) {
        stateMutation.mutate({ id: selectedItem.id, status: "read" });
      } else if ((e.key === "o" || e.key === "O") && selectedItem?.url) {
        window.open(selectedItem.url, "_blank", "noopener,noreferrer");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [items, selectedId, selectedItem, stateMutation]);

  const handleSubChange = (sub: string) => {
    const next = new URLSearchParams(searchParams);
    if (sub) next.set("sub", sub);
    else next.delete("sub");
    setSearchParams(next);
  };

  const handleSelect = (item: ContentItem) => {
    setSelectedId(item.id);
    if (!isWide) setDrawerOpen(true);
  };

  const pendingId = stateMutation.isPending ? stateMutation.variables?.id : undefined;
  const unreadIds = items.filter((i) => !i.user_state || i.user_state === "new").map((i) => i.id);

  return (
    <div className="nw-shell">
      <div className="nw-header">
        <div className="nw-header__title-group">
          <h1 className="nw-header__title">{title}</h1>
          <p className="nw-header__subtitle">{subtitle}</p>
        </div>
        {sources.length > 0 && (
          <div className="nw-freshness">
            {sources.slice(0, 4).map((s) => (
              <span className="nw-freshness__pill" key={`${s.source_name}-${s.content_type}`}>
                <span className="nw-freshness__dot" />
                <span>{SOURCE_LABEL[s.source_name] ?? s.source_name}</span>
                <span className="num">{formatRelativeFreshness(s.latest_published_at)}</span>
              </span>
            ))}
          </div>
        )}
      </div>

      <NewsCommandBar
        subtypes={CHANNEL_SUBTYPES[channel]}
        activeSub={activeSub}
        onSubChange={handleSubChange}
        watchOnly={watchOnly}
        onWatchOnlyChange={setWatchOnly}
        watchCount={watchCount}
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
        showIneffectiveToggle={channel === "research"}
        includeIneffective={includeIneffective}
        onIncludeIneffectiveChange={setIncludeIneffective}
        onMarkPageRead={() => unreadIds.length && batchMutation.mutate(unreadIds)}
        markingRead={batchMutation.isPending}
        canMarkPageRead={unreadIds.length > 0}
      />

      {effectiveStatus && effectiveStatus !== "new" && (
        <Alert
          type="info"
          showIcon
          message={`当前正在查看个人状态为「${effectiveStatus === "processed" ? "待深入" : effectiveStatus === "archived" ? "已归档" : effectiveStatus}」的资讯`}
          closable
          onClose={() => {
            const next = new URLSearchParams(searchParams);
            next.delete("status");
            setSearchParams(next);
          }}
        />
      )}

      <StateWrapper
        loading={feedQuery.isLoading && !feedQuery.data}
        error={feedQuery.error ?? null}
        empty={false}
        onRetry={() => void feedQuery.refetch()}
      >
        {items.length === 0 ? (
          <div
            style={{
              padding: "40px 20px",
              borderRadius: 10,
              border: "1px solid var(--border)",
              background: "var(--bg-elevated)",
              textAlign: "center",
            }}
          >
            <Empty
              description={
                unwiredHint && !debouncedQ && !watchOnly && !unreadOnly && !highOnly
                  ? unwiredHint
                  : channel === "research" && !includeIneffective
                    ? "当前条件下暂无有效研报；可放宽时间窗口或打开「显示被过滤研报」"
                    : "当前筛选条件下暂无匹配资讯"
              }
            />
          </div>
        ) : (
          <div
            className={isWide ? "nw-split" : "nw-split nw-split--single"}
            style={{ opacity: feedQuery.isPlaceholderData ? 0.65 : 1, transition: "opacity 0.14s ease" }}
          >
            <div className="nw-feed-col">
              {viewMode === "table" ? (
                <ContentCompactTable
                  items={items}
                  mode={channel === "research" ? "report" : channel === "announcements" ? "announcement" : "mixed"}
                  selectedId={selectedId ?? undefined}
                  onSelect={handleSelect}
                />
              ) : (
                <ul className="nw-card-list">
                  {items.map((item) => (
                    <ContentCard
                      key={item.id}
                      item={item}
                      selected={item.id === selectedId}
                      pending={pendingId === item.id}
                      onSelect={handleSelect}
                      onUpdateState={(id, status) => stateMutation.mutate({ id, status })}
                    />
                  ))}
                </ul>
              )}

              <div className="nw-pagination">
                <span className="nw-muted num" style={{ fontSize: 12 }}>
                  共 {total} 条 · 键盘快捷键：J/K 切换 · R 标已读 · O 打开原文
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
              <ContentInspector
                item={selectedItem}
                onSelectContentId={(id) => setSelectedId(id)}
              />
            ) : (
              <ContentInspector
                item={selectedItem}
                drawerMode
                drawerOpen={drawerOpen}
                onCloseDrawer={() => setDrawerOpen(false)}
                onSelectContentId={(id) => setSelectedId(id)}
              />
            )}
          </div>
        )}
      </StateWrapper>
    </div>
  );
}
