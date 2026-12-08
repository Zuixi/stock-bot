import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, useLocation, useParams } from "react-router-dom";
import { Spin } from "antd";
import { MainLayout } from "@/app/layouts/MainLayout";
import { RequireAuth } from "@/features/auth";
import { PlaceholderNotice } from "@/shared/ui/PlaceholderNotice";
import { type AppRoute } from "./route-manifest";

const PAGES: Record<string, React.LazyExoticComponent<React.ComponentType>> = {
  LandingPage: lazy(() => import("@/pages/landing")),
  LoginPage: lazy(() => import("@/pages/login")),
  ChangePasswordPage: lazy(() => import("@/pages/change-password")),
  AdminUsersPage: lazy(() => import("@/pages/admin-users")),
  MarketPage: lazy(() => import("@/pages/market")),
  MarketGlobalPage: lazy(() => import("@/pages/market-global")),
  CategoryPage: lazy(() => import("@/pages/market-category")),
  MarketHeatmapPage: lazy(() => import("@/pages/market-heatmap")),
  MarketDataSourcesPage: lazy(() => import("@/pages/market-data-sources")),
  MarketIndexPage: lazy(() => import("@/pages/market-index")),
  MarketRankingsPage: lazy(() => import("@/pages/market-rankings")),
  MarketRegulatoryPage: lazy(() => import("@/pages/market-regulatory")),
  IndustryLevel2Page: lazy(() => import("@/pages/market-industry-level2")),
  IndustryLevel3Page: lazy(() => import("@/pages/market-industry-level3")),
  IndustryLevel4Page: lazy(() => import("@/pages/market-industry-level4")),
  MarketHotSectorsPage: lazy(() => import("@/pages/market-hot-sectors")),
  MarketSentimentMetricPage: lazy(() => import("@/pages/market-sentiment-metric")),
  ConceptBoardPage: lazy(() => import("@/pages/market-concept")),
  StockDetailPage: lazy(() => import("@/pages/stock-detail")),
  MePage: lazy(() => import("@/pages/me")),
  // 2026-11-18 自选独立工作台页（/watchlist 从 redirect 升回真页面；设计文档 §3.4）
  WatchlistPage: lazy(() => import("@/pages/watchlist")),
  IndustryPage: lazy(() => import("@/pages/industry")),
  IndustryWorkbenchPage: lazy(() => import("@/pages/industry/workbench")),
  NewsPage: lazy(() => import("@/pages/news")),
  SearchPage: lazy(() => import("@/pages/search")),
  CompanyPage: lazy(() => import("@/pages/company")),
  MacroPage: lazy(() => import("@/pages/macro")),
  SentimentPage: lazy(() => import("@/pages/sentiment")),
  ValueGraphPage: lazy(() => import("@/pages/valuegraph")),
  StrategyPage: lazy(() => import("@/pages/strategy")),
  RiskPage: lazy(() => import("@/pages/risk")),
  TradePage: lazy(() => import("@/pages/trade")),
};

const PLACEHOLDER_NOTICE: Record<string, { title: string; hint?: string }> = {
  "/company": { title: "公司分析", hint: "9 张公司卡片尚未落地；本页为占位路由，原 /stock/:symbol 已 redirect 到此" },
  "/news": { title: "资讯" },
  "/macro": { title: "宏观分析" },
  "/valuegraph": { title: "价值网图谱" },
  "/strategy": { title: "策略引擎" },
  "/risk": { title: "风险管理" },
  "/trade": { title: "交易执行" },
  "/search": { title: "搜索", hint: "顶栏全局搜索的目标页（跨股票 / 行业 / 指数 / 概念 / 资讯），可见性待定；本任务只保证 ?q= 可达、不 404" },
};

const withSuspense = (node: ReactNode) => (
  <Suspense fallback={<div style={{ display: "flex", justifyContent: "center", alignItems: "center", height: 400 }}><Spin size="large" /></div>}>
    {node}
  </Suspense>
);

function mergeSearch(target: string, sourceSearch: string) {
  if (!sourceSearch) return target;
  const hashAt = target.indexOf("#");
  const hash = hashAt >= 0 ? target.slice(hashAt) : "";
  const base = hashAt >= 0 ? target.slice(0, hashAt) : target;
  const qAt = base.indexOf("?");
  const path = qAt >= 0 ? base.slice(0, qAt) : base;
  const merged = new URLSearchParams(qAt >= 0 ? base.slice(qAt + 1) : "");
  for (const [k, v] of new URLSearchParams(sourceSearch)) if (!merged.has(k)) merged.set(k, v);
  const query = merged.toString();
  return `${path}${query ? `?${query}` : ""}${hash}`;
}

function RedirectTo({ route }: { route: AppRoute }) {
  const params = useParams();
  const { search } = useLocation();
  const target = (route.redirectTo ?? "").replace(/:(\w+)/g, (_, name: string) => {
    const val = params[name] ?? "";
    return name === "tagName" ? encodeURIComponent(val) : val;
  });
  return <Navigate to={mergeSearch(target, search)} replace />;
}

export function renderPageRoute(route: AppRoute): ReactNode {
  const Component = route.component ? PAGES[route.component] : undefined;
  if (!Component) throw new Error(`路由清单里的 component 未注册到 PAGES：${route.path} → ${route.component}`);
  const notice = route.isPlaceholder ? PLACEHOLDER_NOTICE[route.path] : undefined;
  if (route.isPlaceholder && !notice) throw new Error(`占位路由缺少 PLACEHOLDER_NOTICE 文案：${route.path}`);

  const page = (
    <>
      {notice && <PlaceholderNotice title={notice.title} hint={notice.hint} path={route.path} />}
      <Component />
    </>
  );
  if (route.permission) return withSuspense(<RequireAuth permissions={[route.permission]}>{page}</RequireAuth>);
  if (route.requiresAuth) return withSuspense(<RequireAuth>{page}</RequireAuth>);
  return withSuspense(page);
}

export const renderRedirectRoute = (route: AppRoute): ReactNode => <RedirectTo route={route} />;

export function renderRoute(route: AppRoute): ReactNode {
  return route.kind === "layout" ? <MainLayout /> : route.kind === "redirect" ? renderRedirectRoute(route) : renderPageRoute(route);
}
