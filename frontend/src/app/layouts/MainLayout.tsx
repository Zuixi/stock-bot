import { Badge, Button, Grid, Layout, Typography } from "antd";
import {
  BarChartOutlined, FundOutlined, ReadOutlined, BankOutlined, GlobalOutlined,
  DashboardOutlined, DeploymentUnitOutlined, ExperimentOutlined, SafetyCertificateOutlined, StarOutlined, SwapOutlined,
} from "@ant-design/icons";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { SearchBar } from "@/features/search/components/SearchBar";
import { UserMenu, useAuthStore } from "@/features/auth";
import { ThemeToggle, AppFooter } from "@/shared/ui";
import { ErrorBoundary } from "@/shared/ui/ErrorBoundary";
import { routePatternKey } from "@/app/router/routeKey";
import { ModuleSideNav, NavTree, matchActiveKey, type NavItem, type NavNode, type NavVisibility } from "@/features/nav";
import { WatchlistDrawer } from "@/features/watchlist/components/WatchlistDrawer";
import { fetchTriageBadge, triageHitCount } from "@/shared/api/triage";
import { MARKET_MODULE_TREE, NAV_ROOTS } from "@/app/router/route-manifest";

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
const TOP_NAV_STYLE: React.CSSProperties = {
  flex: 1,
  minWidth: 0,
  border: "none",
  background: "transparent",
  justifyContent: "flex-end",
};

export function MainLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { hasPermission } = useAuthStore();
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const screens = Grid.useBreakpoint();

  const visible = useCallback((v: NavVisibility) =>
    v.kind === "public" ? true : v.kind === "authenticated" ? isAuthenticated : hasPermission(v.permission),
  [hasPermission, isAuthenticated]);

  const navNodes = useMemo(() => TOP_NAV.filter((i) => visible(i.visibility)).map((i) => i.nav), [visible]);
  const moduleTree = useMemo(
    () => (location.pathname === "/market" || location.pathname.startsWith("/market/") ? MARKET_MODULE_TREE : EMPTY_TREE),
    [location.pathname]
  );

  const moduleDefaultOpenKeys = useMemo(() => {
    const activeKey = matchActiveKey(moduleTree, location.pathname);
    if (!activeKey) return undefined;
    const ancestors: string[] = [];
    const walk = (list: NavNode[], trail: string[]): boolean =>
      list.some((node) => {
        if (node.key === activeKey) { ancestors.push(...trail); return true; }
        return node.children?.length ? walk(node.children, [...trail, node.key]) : false;
      });
    return walk(moduleTree, []) && ancestors.length ? ancestors : undefined;
  }, [moduleTree, location.pathname]);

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
    location.pathname === "/company" ||
    location.pathname.startsWith("/company/") ||
    location.pathname === "/industry" ||
    location.pathname.startsWith("/industry/");

  return (
    <Layout style={{ height: "100dvh", background: "var(--bg-page)", overflow: "hidden" }}>
      <Header style={{ display: "flex", alignItems: "center", gap: 20, padding: "0 24px", borderBottom: "1px solid var(--border)", zIndex: 100, background: "var(--bg-panel)" }}>
        <Typography.Title level={4} style={{ margin: 0, whiteSpace: "nowrap", color: "var(--accent)", cursor: "pointer" }} onClick={() => navigate("/market")}>
          StockBot
        </Typography.Title>
        <div style={{ flex: "0 1 220px", minWidth: 0, maxWidth: 560, display: "flex" }}><SearchBar /></div>
        <div data-testid="primary-nav" style={{ flex: "1 1 auto", minWidth: 0, display: "flex" }}>
          <NavTree nodes={navNodes} mode="horizontal" style={TOP_NAV_STYLE} data-testid="top-nav" />
        </div>
        {triageHits != null && triageHits > 0 ? <Badge count={triageHits} size="small">{watchBtn}</Badge> : watchBtn}
        <ThemeToggle />
        <UserMenu />
      </Header>

      <Layout style={{ flex: 1, minHeight: 0, overflow: "hidden" }}>
        {screens.lg ? <ModuleSideNav nodes={moduleTree} defaultOpenKeys={moduleDefaultOpenKeys} collapsed={!screens.xxl} /> : null}
        <Content style={{ padding: "16px 24px", width: "100%", minWidth: 0, overflowY: "auto", scrollbarGutter: "stable", overscrollBehavior: "contain", overflowAnchor: "none" }}>
          <div style={isWideWorkspace ? undefined : { maxWidth: 1400, margin: "0 auto" }}>
            <ErrorBoundary resetKey={routePatternKey(location.pathname)}>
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
