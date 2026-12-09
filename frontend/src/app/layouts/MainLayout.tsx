import { Badge, Button, Layout, Typography } from "antd";
import {
  BarChartOutlined, FundOutlined, ReadOutlined, BankOutlined, GlobalOutlined,
  DashboardOutlined, DeploymentUnitOutlined, ExperimentOutlined, SafetyCertificateOutlined, StarOutlined, SwapOutlined,
} from "@ant-design/icons";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { SearchBar } from "@/features/search/components/SearchBar";
import { UserMenu, useAuthStore } from "@/features/auth";
import { AppFooter, ErrorBoundary, ThemeToggle } from "@/shared/ui";
import { ModuleMobileBar, ModuleSideNav, NavTree, attachModuleIcons, matchActiveKey, type NavItem, type NavNode, type NavVisibility } from "@/features/nav";
import { WatchlistDrawer } from "@/features/watchlist/components/WatchlistDrawer";
import { fetchTriageBadge, triageHitCount } from "@/shared/api/triage";
import { fetchContentNavSummary, type ContentNavSummary } from "@/shared/api/content";
import { prefetchSentimentNavPath } from "@/features/sentiment/prefetch";
import { prefetchRiskEntry, prefetchRiskNavPath } from "@/features/risk/prefetch";
import { MARKET_MODULE_TREE, NAV_ROOTS, NEWS_MODULE_TREE, RISK_MODULE_TREE, SENTIMENT_MODULE_TREE } from "@/app/router/route-manifest";
import { routeOutletKey } from "@/app/router/routeKey";

const { Header, Content } = Layout;

const NAV_PRESENTATION: Record<string, { icon: ReactNode; visibility: NavVisibility }> = {
  "/market": { icon: <BarChartOutlined />, visibility: { kind: "public" } },
  "/news": { icon: <ReadOutlined />, visibility: { kind: "authenticated" } },
  "/industry": { icon: <FundOutlined />, visibility: { kind: "permission", permission: "research:read" } },
  "/company": { icon: <BankOutlined />, visibility: { kind: "public" } },
  "/macro": { icon: <GlobalOutlined />, visibility: { kind: "authenticated" } },
  "/sentiment": { icon: <DashboardOutlined />, visibility: { kind: "permission", permission: "research:read" } },
  "/valuegraph": { icon: <DeploymentUnitOutlined />, visibility: { kind: "authenticated" } },
  "/strategy": { icon: <ExperimentOutlined />, visibility: { kind: "authenticated" } },
  "/risk": { icon: <SafetyCertificateOutlined />, visibility: { kind: "authenticated" } },
  "/trade": { icon: <SwapOutlined />, visibility: { kind: "authenticated" } },
};

const TOP_NAV: NavItem[] = NAV_ROOTS.map((nav) => {
  const presentation = NAV_PRESENTATION[nav.path];
  if (!presentation) throw new Error(`NAV_ROOTS 里的 ${nav.path} 缺少 NAV_PRESENTATION 配置`);
  return { nav: { key: nav.path, title: nav.title, path: nav.path }, visibility: presentation.visibility };
});

const EMPTY_TREE: NavNode[] = [];
const MARKET_TREE_WITH_ICONS = attachModuleIcons(MARKET_MODULE_TREE);
const NEWS_TREE_WITH_ICONS = attachModuleIcons(NEWS_MODULE_TREE);
const SENTIMENT_TREE_WITH_ICONS = attachModuleIcons(SENTIMENT_MODULE_TREE);
const RISK_TREE_WITH_ICONS = attachModuleIcons(RISK_MODULE_TREE);
const SIDEBAR_STORAGE_KEY = "stockbot.sidebar.collapsed";

function readDesktopSidebarCollapsed(): boolean {
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

function useSidebarBreakpoints(): { lg: boolean; xl: boolean } {
  const [bp, setBp] = useState(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return { lg: true, xl: true };
    }
    return {
      lg: window.matchMedia("(min-width: 992px)").matches,
      xl: window.matchMedia("(min-width: 1200px)").matches,
    };
  });

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mqLg = window.matchMedia("(min-width: 992px)");
    const mqXl = window.matchMedia("(min-width: 1200px)");
    const sync = () => {
      const nextLg = mqLg.matches;
      const nextXl = mqXl.matches;
      setBp((prev) => (prev.lg === nextLg && prev.xl === nextXl ? prev : { lg: nextLg, xl: nextXl }));
    };
    sync();
    mqLg.addEventListener("change", sync);
    mqXl.addEventListener("change", sync);
    return () => {
      mqLg.removeEventListener("change", sync);
      mqXl.removeEventListener("change", sync);
    };
  }, []);

  return bp;
}
const TOP_NAV_STYLE: React.CSSProperties = {
  flex: 1,
  minWidth: 0,
  border: "none",
  background: "transparent",
  justifyContent: "flex-end",
};

function decorateNewsTree(nodes: NavNode[], summary?: ContentNavSummary): NavNode[] {
  if (!summary) return nodes;
  const metaMap: Record<string, string | undefined> = {
    "news-brief": summary.watchlist_hits > 0 ? `★${summary.watchlist_hits}` : undefined,
    "news-ann-all": summary.channels.announcements?.total ? String(summary.channels.announcements.total) : undefined,
    "news-ann-periodic": summary.channels.ann_periodic?.total ? String(summary.channels.ann_periodic.total) : undefined,
    "news-ann-adhoc": summary.channels.ann_adhoc?.total ? String(summary.channels.ann_adhoc.total) : undefined,
    "news-ann-forecast": summary.channels.ann_forecast?.total ? String(summary.channels.ann_forecast.total) : undefined,
    "news-ann-inquiry": summary.channels.ann_inquiry?.total ? String(summary.channels.ann_inquiry.total) : undefined,
    "news-res-broker": summary.channels.res_broker?.total ? String(summary.channels.res_broker.total) : undefined,
    "news-mkt-lhb": summary.dragon_tiger.row_count ? String(summary.dragon_tiger.row_count) : undefined,
    "news-mkt-block": summary.block_trades.row_count ? String(summary.block_trades.row_count) : undefined,
    "news-my-watch": summary.watchlist_hits ? String(summary.watchlist_hits) : undefined,
    "news-my-proc": summary.processed_count ? String(summary.processed_count) : undefined,
    "news-my-arch": summary.archived_count ? String(summary.archived_count) : undefined,
  };
  const walk = (list: NavNode[]): NavNode[] =>
    list.map((n) => ({
      ...n,
      meta: metaMap[n.key],
      children: n.children ? walk(n.children) : undefined,
    }));
  return walk(nodes);
}

export function MainLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuthStore();
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const sideBp = useSidebarBreakpoints();
  const [desktopCollapsed, setDesktopCollapsed] = useState<boolean>(readDesktopSidebarCollapsed);
  const [compactExpanded, setCompactExpanded] = useState(false);

  // Reset temporary narrow-screen expansion whenever viewport crosses the xl (1200px) threshold
  // so moving a window across monitors always adapts cleanly without locking stale state.
  useEffect(() => {
    setCompactExpanded(false);
  }, [sideBp.xl]);

  const sideNavCollapsed = sideBp.xl ? desktopCollapsed : !compactExpanded;
  const handleToggleSideNav = useCallback(() => {
    if (sideBp.xl) {
      setDesktopCollapsed((prev) => {
        const next = !prev;
        try {
          window.localStorage.setItem(SIDEBAR_STORAGE_KEY, next ? "1" : "0");
        } catch {
          // Ignore storage failures in restricted browsing contexts.
        }
        return next;
      });
    } else {
      setCompactExpanded((prev) => !prev);
    }
  }, [sideBp.xl]);

  const visible = useCallback((v: NavVisibility) =>
    v.kind === "public" ? true : v.kind === "authenticated" ? isAuthenticated : hasPermission(v.permission),
  [hasPermission, isAuthenticated]);

  const isMarketRoute = location.pathname === "/market" || location.pathname.startsWith("/market/");
  const isNewsRoute = location.pathname === "/news" || location.pathname.startsWith("/news/");
  const isSentimentRoute = location.pathname === "/sentiment" || location.pathname.startsWith("/sentiment/");
  const isRiskRoute = location.pathname === "/risk" || location.pathname.startsWith("/risk/");
  const moduleKey = isMarketRoute ? "market" : isNewsRoute ? "news" : isSentimentRoute ? "sentiment" : isRiskRoute ? "risk" : "none";

  const newsNavSummaryQuery = useQuery({
    queryKey: ["content-nav-summary"],
    queryFn: fetchContentNavSummary,
    enabled: isAuthenticated && isNewsRoute,
    staleTime: 60_000,
    retry: false,
  });

  const navNodes = useMemo(() => TOP_NAV.filter((i) => visible(i.visibility)).map((i) => i.nav), [visible]);
  const moduleTree = useMemo(
    () =>
      isMarketRoute
        ? MARKET_TREE_WITH_ICONS
        : isNewsRoute
          ? decorateNewsTree(NEWS_TREE_WITH_ICONS, newsNavSummaryQuery.data)
          : isSentimentRoute
            ? SENTIMENT_TREE_WITH_ICONS
            : isRiskRoute
              ? RISK_TREE_WITH_ICONS
              : EMPTY_TREE,
    [isMarketRoute, isNewsRoute, isSentimentRoute, isRiskRoute, newsNavSummaryQuery.data]
  );

  const moduleDefaultOpenKeys = useMemo(() => {
    if (isNewsRoute) {
      return ["news-announcements", "news-research", "news-market", "news-policy", "news-personal"];
    }
    if (isSentimentRoute) {
      return ["sentiment-market"];
    }
    const activeKey = matchActiveKey(moduleTree, location.pathname, location.search);
    if (!activeKey) return undefined;
    const ancestors: string[] = [];
    const walk = (list: NavNode[], trail: string[]): boolean =>
      list.some((node) => {
        if (node.key === activeKey) { ancestors.push(...trail); return true; }
        return node.children?.length ? walk(node.children, [...trail, node.key]) : false;
      });
    return walk(moduleTree, []) && ancestors.length ? ancestors : undefined;
  }, [isNewsRoute, isSentimentRoute, moduleTree, location.pathname, location.search]);

  const triageBadgeQuery = useQuery({
    queryKey: ["triage"],
    queryFn: fetchTriageBadge,
    enabled: isAuthenticated,
    staleTime: 30_000,
    retry: false,
  });
  const triageHits = triageHitCount(triageBadgeQuery.data);
  const watchBtn = (
    <Button
      type="text"
      icon={<StarOutlined />}
      aria-label="我的自选"
      data-testid="watchlist-drawer-trigger"
      onClick={() => setDrawerOpen(true)}
    />
  );

  const isWideWorkspace =
    moduleTree.length > 0 ||
    isRiskRoute ||
    location.pathname === "/company" ||
    location.pathname.startsWith("/company/") ||
    location.pathname === "/industry" ||
    location.pathname.startsWith("/industry/");

  const handleTopNavHover = useCallback(
    (node: NavNode) => {
      if (!isAuthenticated || !node.path) return;
      if (node.path === "/risk") {
        prefetchRiskEntry(queryClient);
      } else if (node.path === "/sentiment" && hasPermission("research:read")) {
        prefetchSentimentNavPath("/sentiment", queryClient);
      }
    },
    [hasPermission, isAuthenticated, queryClient],
  );

  const handleSideNavHover = useCallback(
    (node: NavNode) => {
      if (!node.path) return;
      if (isSentimentRoute) {
        prefetchSentimentNavPath(node.path, queryClient);
      } else if (isRiskRoute) {
        prefetchRiskNavPath(node.path, queryClient);
      }
    },
    [isRiskRoute, isSentimentRoute, queryClient],
  );

  return (
    <Layout style={{ height: "100dvh", background: "var(--bg-page)", overflow: "hidden" }}>
      <Header style={{ display: "flex", alignItems: "center", gap: 20, padding: "0 24px", borderBottom: "1px solid var(--border)", zIndex: 100, background: "var(--bg-panel)" }}>
        <Typography.Title level={4} style={{ margin: 0, whiteSpace: "nowrap", color: "var(--accent)", cursor: "pointer" }} onClick={() => navigate("/market")}>
          StockBot
        </Typography.Title>
        <div style={{ flex: "0 1 220px", minWidth: 0, maxWidth: 560, display: "flex" }}><SearchBar /></div>
        <div data-testid="primary-nav" style={{ flex: "1 1 auto", minWidth: 0, display: "flex" }}>
          <NavTree nodes={navNodes} mode="horizontal" onItemHover={handleTopNavHover} style={TOP_NAV_STYLE} data-testid="top-nav" />
        </div>
        {triageHits != null && triageHits > 0 ? <Badge count={triageHits} size="small">{watchBtn}</Badge> : watchBtn}
        <ThemeToggle />
        <UserMenu />
      </Header>

      <Layout style={{ flex: 1, minHeight: 0, overflow: "hidden" }}>
        {sideBp.lg ? (
          <ModuleSideNav
            key={moduleKey}
            nodes={moduleTree}
            defaultOpenKeys={moduleDefaultOpenKeys}
            collapsed={sideNavCollapsed}
            onItemHover={isSentimentRoute || isRiskRoute ? handleSideNavHover : undefined}
            onToggleCollapse={handleToggleSideNav}
          />
        ) : null}
        <Content style={{ padding: moduleTree.length ? "16px 20px" : "16px 24px", width: "100%", minWidth: 0, overflowY: "auto", scrollbarGutter: "stable", overscrollBehavior: "contain", overflowAnchor: "none" }}>
          <div style={isWideWorkspace ? undefined : { maxWidth: 1400, margin: "0 auto" }}>
            {!sideBp.lg && moduleTree.length > 0 ? <ModuleMobileBar nodes={moduleTree} /> : null}
            <ErrorBoundary resetKey={routeOutletKey(location.pathname)}>
              <Outlet />
            </ErrorBoundary>
          </div>
        </Content>
      </Layout>

      <AppFooter />
      <WatchlistDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} />
    </Layout>
  );
}
