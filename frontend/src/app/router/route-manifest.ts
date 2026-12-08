export const NAV_ROOTS = [
  { path: "/market", title: "市场" },
  { path: "/news", title: "资讯" },
  { path: "/industry", title: "行业分析" },
  { path: "/company", title: "公司分析" },
  { path: "/macro", title: "宏观分析" },
  { path: "/sentiment", title: "情绪分析" },
  { path: "/valuegraph", title: "价值网图谱" },
  { path: "/strategy", title: "策略引擎" },
  { path: "/risk", title: "风险管理" },
  { path: "/trade", title: "交易执行" },
] as const;

export type NavVisibility =
  | { kind: "public" }
  | { kind: "authenticated" }
  | { kind: "permission"; permission: string };

export type RouteKind = "page" | "redirect" | "layout";

export interface NavNode {
  key: string;
  title: string;
  path?: string;
  children?: NavNode[];
}

export interface AppRoute {
  key: string;
  path: string;
  kind: RouteKind;
  component?: string;
  redirectTo?: string;
  isPlaceholder?: boolean;
  requiresAuth?: boolean;
  permission?: string;
  parent?: string;
}

export const ROUTES: AppRoute[] = [
  { key: "landing", path: "/", kind: "page", component: "LandingPage" },
  { key: "main", path: "", kind: "layout" },
  { key: "login", path: "/login", kind: "page", component: "LoginPage", parent: "main" },
  { key: "market", path: "/market", kind: "page", component: "MarketPage", parent: "main" },
  { key: "market-global", path: "/market/global", kind: "page", component: "MarketGlobalPage", parent: "main" },
  { key: "market-industry", path: "/market/industry", kind: "page", component: "CategoryPage", parent: "main" },
  { key: "market-industry-l2", path: "/market/industry/:level1Code", kind: "page", component: "IndustryLevel2Page", parent: "main" },
  { key: "market-industry-l3", path: "/market/industry/:level1Code/:level2Code", kind: "page", component: "IndustryLevel3Page", parent: "main" },
  { key: "market-industry-l4", path: "/market/industry/:level1Code/:level2Code/:level3Code", kind: "page", component: "IndustryLevel4Page", parent: "main" },
  { key: "market-heatmap", path: "/market/heatmap", kind: "page", component: "MarketHeatmapPage", parent: "main" },
  { key: "market-data-sources", path: "/market/data-sources", kind: "page", component: "MarketDataSourcesPage", parent: "main" },
  { key: "market-rankings", path: "/market/rankings/:key", kind: "page", component: "MarketRankingsPage", parent: "main" },
  { key: "market-regulatory", path: "/market/regulatory", kind: "page", component: "MarketRegulatoryPage", parent: "main" },
  { key: "market-index", path: "/market/index/:tsCode", kind: "page", component: "MarketIndexPage", parent: "main" },
  { key: "market-hot-sectors", path: "/market/hot-sectors/:category", kind: "page", component: "MarketHotSectorsPage", parent: "main" },
  { key: "market-concept", path: "/market/concept/:boardCode", kind: "page", component: "ConceptBoardPage", parent: "main" },
  { key: "market-sentiment-metric", path: "/market/sentiment/:metric", kind: "page", component: "MarketSentimentMetricPage", parent: "main" },
  { key: "company", path: "/company", kind: "page", component: "CompanyPage", isPlaceholder: true, parent: "main" },
  { key: "company-symbol", path: "/company/:symbol", kind: "page", component: "StockDetailPage", parent: "main" },
  { key: "industry", path: "/industry", kind: "page", component: "IndustryPage", permission: "research:read", parent: "main" },
  { key: "industry-workbench", path: "/industry/:industryKey", kind: "page", component: "IndustryWorkbenchPage", permission: "research:read", parent: "main" },
  { key: "sentiment", path: "/sentiment", kind: "page", component: "SentimentPage", permission: "research:read", parent: "main" },
  { key: "admin-users", path: "/admin/users", kind: "page", component: "AdminUsersPage", permission: "users:manage", parent: "main" },
  { key: "change-password", path: "/change-password", kind: "page", component: "ChangePasswordPage", requiresAuth: true, parent: "main" },
  { key: "news", path: "/news", kind: "page", component: "NewsPage", parent: "main" },
  { key: "macro", path: "/macro", kind: "page", component: "MacroPage", isPlaceholder: true, parent: "main" },
  { key: "valuegraph", path: "/valuegraph", kind: "page", component: "ValueGraphPage", isPlaceholder: true, parent: "main" },
  { key: "strategy", path: "/strategy", kind: "page", component: "StrategyPage", isPlaceholder: true, parent: "main" },
  { key: "risk", path: "/risk", kind: "page", component: "RiskPage", isPlaceholder: true, parent: "main" },
  { key: "trade", path: "/trade", kind: "page", component: "TradePage", isPlaceholder: true, parent: "main" },
  { key: "search", path: "/search", kind: "page", component: "SearchPage", isPlaceholder: true, parent: "main" },
  { key: "me", path: "/me", kind: "page", component: "MePage", requiresAuth: true, parent: "main" },
  { key: "watchlist", path: "/watchlist", kind: "page", component: "WatchlistPage", requiresAuth: true, parent: "main" },
  { key: "legacy-market-category", path: "/market/category", kind: "redirect", redirectTo: "/market/industry", parent: "main" },
  { key: "legacy-index", path: "/index/:tsCode", kind: "redirect", redirectTo: "/market/index/:tsCode", parent: "main" },
  { key: "legacy-stock", path: "/stock/:symbol", kind: "redirect", redirectTo: "/company/:symbol", parent: "main" },
  { key: "legacy-research", path: "/research", kind: "redirect", redirectTo: "/industry", parent: "main" },
  { key: "legacy-research-industry", path: "/research/:industryKey", kind: "redirect", redirectTo: "/industry/:industryKey", parent: "main" },
  { key: "legacy-tags", path: "/tags", kind: "redirect", redirectTo: "/me?tab=tags", parent: "main" },
  { key: "legacy-tag-detail", path: "/tags/:tagName", kind: "redirect", redirectTo: "/me?tab=tags&name=:tagName", parent: "main" },
];

export const getPageRoutes = () => ROUTES.filter((r) => r.kind === "page");
export const getRedirectRoutes = () => ROUTES.filter((r) => r.kind === "redirect");
export const getPlaceholderRoutes = () => ROUTES.filter((r) => r.isPlaceholder);
export const getRoutePaths = () => ROUTES.filter((r) => r.path).map((r) => r.path);

export const MARKET_MODULE_TREE: NavNode[] = [
  { key: "market-overview", title: "行情总览", path: "/market" },
  { key: "market-industry-tree", title: "申万行业", path: "/market/industry" },
  {
    key: "market-boards",
    title: "板块中心",
    children: [
      { key: "market-boards-industry", title: "行业板块", path: "/market/hot-sectors/industry" },
      { key: "market-boards-concept", title: "概念板块", path: "/market/hot-sectors/concept" },
      { key: "market-boards-region", title: "地域板块", path: "/market/hot-sectors/region" },
    ],
  },
  { key: "market-heatmap-leaf", title: "热力图", path: "/market/heatmap" },
  { key: "market-rankings-leaf", title: "A股排行", path: "/market/rankings/market_cap" },
  { key: "market-regulatory-leaf", title: "监管雷达", path: "/market/regulatory" },
  { key: "market-global-leaf", title: "全球市场", path: "/market/global" },
  { key: "market-data-sources-leaf", title: "数据版图", path: "/market/data-sources" },
];
