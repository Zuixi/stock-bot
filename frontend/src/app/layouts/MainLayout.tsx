import { Layout, Typography } from "antd";
import {
  BarChartOutlined, FundOutlined, ReadOutlined, BankOutlined, GlobalOutlined,
  DashboardOutlined, DeploymentUnitOutlined, ExperimentOutlined, SafetyCertificateOutlined, SwapOutlined,
} from "@ant-design/icons";
import { Outlet, useNavigate } from "react-router-dom";
import { SearchBar } from "@/features/search/components/SearchBar";
import { UserMenu, useAuthStore } from "@/features/auth";
import { ThemeToggle } from "@/shared/ui";
import { ModuleSideNav, NavTree, type NavItem, type NavNode, type NavVisibility } from "@/features/nav";
import { useCallback, useMemo, type ReactNode } from "react";
import { NAV_ROOTS } from "@/app/router/route-manifest";

const { Header, Content, Footer } = Layout;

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

const MODULE_TREE: NavNode[] = [];

export function MainLayout() {
  const navigate = useNavigate();
  const { hasPermission } = useAuthStore();
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);

  const visible = useCallback((v: NavVisibility) =>
    v.kind === "public" ? true : v.kind === "authenticated" ? isAuthenticated : hasPermission(v.permission),
  [hasPermission, isAuthenticated]);

  const navNodes = useMemo(() => TOP_NAV.filter((i) => visible(i.visibility)).map((i) => i.nav), [visible]);

  return (
    <Layout style={{ minHeight: "100vh", background: "var(--bg-page)" }}>
      <Header style={{ display: "flex", alignItems: "center", gap: 20, padding: "0 24px", borderBottom: "1px solid var(--border)", position: "sticky", top: 0, zIndex: 100, background: "var(--bg-panel)" }}>
        <Typography.Title level={4} style={{ margin: 0, whiteSpace: "nowrap", color: "var(--accent)", cursor: "pointer" }} onClick={() => navigate("/market")}>
          StockBot
        </Typography.Title>
        <div style={{ flex: "0 1 220px", minWidth: 0, maxWidth: 560, display: "flex" }}><SearchBar /></div>
        <div data-testid="primary-nav" style={{ flex: "1 1 auto", minWidth: 0, display: "flex" }}>
          <NavTree nodes={navNodes} mode="horizontal" style={{ flex: 1, minWidth: 0, border: "none", background: "transparent", justifyContent: "flex-end" }} data-testid="top-nav" />
        </div>
        <ThemeToggle />
        <UserMenu />
      </Header>
      <Layout>
        <ModuleSideNav nodes={MODULE_TREE} />
        <Content style={{ padding: "16px 24px", maxWidth: 1400, width: "100%", margin: "0 auto" }}><Outlet /></Content>
      </Layout>
      <Footer style={{ textAlign: "center", color: "var(--text-secondary)", fontSize: 12 }}>
        本站数据仅供参考，不构成投资建议。StockBot ©{new Date().getFullYear()}
      </Footer>
    </Layout>
  );
}
