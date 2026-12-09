import { lazy, Suspense, useState } from "react";
import { Alert, Button, Grid, Skeleton, Space, Spin, message } from "antd";
import { ImportOutlined, PlusOutlined, SafetyCertificateOutlined } from "@ant-design/icons";
import { useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  fetchRiskDashboard,
  importRiskPositions,
  type RiskDataSource,
} from "@/shared/api/risk";
import { RiskCommandBar } from "@/features/risk/components/RiskCommandBar";
import { RiskOverviewView } from "@/features/risk/components/RiskOverviewView";
import { RiskSectionGuard } from "@/features/risk/components/RiskSectionGuard";
import "@/features/risk/risk.css";

const RiskPositionsView = lazy(() =>
  import("@/features/risk/components/RiskPositionsView").then((m) => ({ default: m.RiskPositionsView })),
);
const RiskPortfolioView = lazy(() =>
  import("@/features/risk/components/RiskPortfolioView").then((m) => ({ default: m.RiskPortfolioView })),
);
const RiskSystemicView = lazy(() =>
  import("@/features/risk/components/RiskSystemicView").then((m) => ({ default: m.RiskSystemicView })),
);
const RiskRulesAuditView = lazy(() =>
  import("@/features/risk/components/RiskRulesAuditView").then((m) => ({ default: m.RiskRulesAuditView })),
);
const PortfolioEditorModal = lazy(() =>
  import("@/features/risk/components/PortfolioEditorModal").then((m) => ({ default: m.PortfolioEditorModal })),
);

function RiskDashboardSkeleton() {
  return (
    <div className="rk-shell" aria-busy="true">
      <div className="rk-panel">
        <Skeleton active title={{ width: "28%" }} paragraph={{ rows: 2 }} />
      </div>
      <div className="rk-kpis">
        {[0, 1, 2, 3].map((k) => (
          <div key={k} className="rk-kpi">
            <Skeleton active title={{ width: "55%" }} paragraph={{ rows: 1 }} />
          </div>
        ))}
      </div>
      <div className="rk-grid-2">
        <div className="rk-panel">
          <Skeleton active title={{ width: "36%" }} paragraph={{ rows: 6 }} />
        </div>
        <div className="rk-panel">
          <Skeleton active title={{ width: "42%" }} paragraph={{ rows: 6 }} />
        </div>
      </div>
    </div>
  );
}

const subviewFallback = (
  <div style={{ padding: 48, textAlign: "center" }}>
    <Spin />
  </div>
);

const MOBILE_CHANNELS = [
  { path: "/risk", label: "风控驾驶舱" },
  { path: "/risk/positions", label: "个股防线" },
  { path: "/risk/portfolio", label: "暴露与压测" },
  { path: "/risk/systemic", label: "系统性预案" },
  { path: "/risk/rules", label: "规则与审计" },
] as const;

const VIEW_META: Record<string, { title: string; subtitle: string }> = {
  "/risk": {
    title: "风控驾驶舱",
    subtitle: "四级回撤滑行道 · 历史模拟 VaR/CVaR · 待处置违规与水下回撤曲线",
  },
  "/risk/positions": {
    title: "个股防线台账",
    subtitle: "三线合一止损标尺 · 止损缓冲与最大止损额 · 边际风险贡献与变现天数",
  },
  "/risk/portfolio": {
    title: "组合暴露与压测",
    subtitle: "事前开仓 What-If · 申万行业集中度 · 相关性矩阵与情景压力测试",
  },
  "/risk/systemic": {
    title: "系统性风险预案",
    subtitle: "市场状态机 · 情绪与流动性雷达 · 黑天鹅扫描与分级应急清单",
  },
  "/risk/rules": {
    title: "规则引擎与审计",
    subtitle: "集中度/回撤/止损阈值配置 · 90日人工豁免与违纪成本归因台账",
  },
};

export default function RiskPage() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const screens = Grid.useBreakpoint();
  const queryClient = useQueryClient();

  const [source, setSource] = useState<RiskDataSource>("portfolio");
  const [windowDays, setWindowDays] = useState<number>(250);
  const [editorOpen, setEditorOpen] = useState(false);

  const dashboardQuery = useQuery({
    queryKey: ["risk-dashboard", source, windowDays],
    queryFn: () => fetchRiskDashboard({ source, window: windowDays }),
    staleTime: 60_000,
    placeholderData: (prev) => prev,
  });

  const importWatchlistMutation = useMutation({
    mutationFn: () => importRiskPositions({ from_watchlist: true, replace: false }),
    onSuccess: (res) => {
      message.success(`已从自选股镜像导入 ${res.positions.length} 只标的`);
      setSource("portfolio");
      void queryClient.invalidateQueries({ queryKey: ["risk-portfolio"] });
      void queryClient.invalidateQueries({ queryKey: ["risk-dashboard"] });
      void queryClient.invalidateQueries({ queryKey: ["risk-stress-test"] });
    },
    onError: (err: Error) => message.error(err.message || "从自选股导入失败"),
  });

  const dashboard = dashboardQuery.data;
  const meta = VIEW_META[pathname] ?? VIEW_META["/risk"];

  const mobileBar = !screens.lg ? (
    <div className="rk-mobile-nav">
      {MOBILE_CHANNELS.map((ch) => (
        <button
          key={ch.path}
          type="button"
          className={`rk-chip-btn ${pathname === ch.path ? "rk-chip-btn--active" : ""}`}
          onClick={() => navigate(ch.path)}
        >
          {ch.label}
        </button>
      ))}
    </div>
  ) : null;

  const renderPortfolioBoundBody = () => {
    if (dashboardQuery.isLoading && !dashboard) {
      return <RiskDashboardSkeleton />;
    }

    if (dashboardQuery.isError || !dashboard) {
      return (
        <Alert
          type="error"
          showIcon
          message="风控驾驶舱数据加载失败"
          description={(dashboardQuery.error as Error)?.message || "请检查网络或稍后重试"}
          action={
            <Button size="small" onClick={() => void dashboardQuery.refetch()}>
              重试
            </Button>
          }
        />
      );
    }

    if (dashboard.effective_source === "empty") {
      return (
        <div className="rk-empty">
          <SafetyCertificateOutlined style={{ fontSize: 36, color: "var(--accent)" }} />
          <h2 style={{ margin: 0, fontSize: 18 }}>尚未配置风控持仓台账</h2>
          <p style={{ margin: 0, maxWidth: 480, color: "var(--text-secondary)", fontSize: 13 }}>
            录入您的实际持仓与可用现金，或从自选股一键镜像导入，系统将立即计算回撤滑行道、历史模拟 VaR/CVaR、三线合一止损与行业暴露。
          </p>
          <Space wrap style={{ marginTop: 6 }}>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditorOpen(true)}>
              录入我的持仓
            </Button>
            <Button
              icon={<ImportOutlined />}
              loading={importWatchlistMutation.isPending}
              onClick={() => importWatchlistMutation.mutate()}
            >
              从自选股一键镜像导入
            </Button>
          </Space>
        </div>
      );
    }

    if (pathname === "/risk/positions") {
      return (
        <RiskSectionGuard title="个股防线台账" resetKey={`${pathname}:${source}:${windowDays}`}>
          <Suspense fallback={subviewFallback}>
            <RiskPositionsView dashboard={dashboard} />
          </Suspense>
        </RiskSectionGuard>
      );
    }
    if (pathname === "/risk/portfolio") {
      return (
        <RiskSectionGuard title="组合暴露与压测" resetKey={`${pathname}:${source}:${windowDays}`}>
          <Suspense fallback={subviewFallback}>
            <RiskPortfolioView dashboard={dashboard} source={source} />
          </Suspense>
        </RiskSectionGuard>
      );
    }
    return (
      <RiskSectionGuard title="风控驾驶舱" resetKey={`${pathname}:${source}:${windowDays}`}>
        <RiskOverviewView dashboard={dashboard} />
      </RiskSectionGuard>
    );
  };

  let body: React.ReactNode;
  if (pathname === "/risk/systemic") {
    body = (
      <RiskSectionGuard title="系统性风险预案" resetKey={pathname}>
        <Suspense fallback={subviewFallback}>
          <RiskSystemicView />
        </Suspense>
      </RiskSectionGuard>
    );
  } else if (pathname === "/risk/rules") {
    body = (
      <RiskSectionGuard title="规则引擎与审计" resetKey={pathname}>
        <Suspense fallback={subviewFallback}>
          <RiskRulesAuditView />
        </Suspense>
      </RiskSectionGuard>
    );
  } else {
    body = renderPortfolioBoundBody();
  }

  return (
    <div className="rk-shell">
      {mobileBar}
      <RiskCommandBar
        title={meta.title}
        subtitle={meta.subtitle}
        source={source}
        onSourceChange={setSource}
        windowDays={windowDays}
        onWindowChange={setWindowDays}
        dashboard={dashboard}
        isFetching={dashboardQuery.isFetching}
        onRefresh={() => {
          void dashboardQuery.refetch();
          void queryClient.invalidateQueries({ queryKey: ["risk-systemic"] });
          void queryClient.invalidateQueries({ queryKey: ["risk-audit"] });
        }}
        onOpenEditor={() => setEditorOpen(true)}
      />
      {body}
      {editorOpen && (
        <Suspense fallback={null}>
          <PortfolioEditorModal open={editorOpen} onClose={() => setEditorOpen(false)} />
        </Suspense>
      )}
    </div>
  );
}
