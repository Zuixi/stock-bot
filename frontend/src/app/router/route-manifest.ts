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
  { key: "company", path: "/company", kind: "page", component: "CompanyPage", parent: "main" },
  { key: "company-symbol", path: "/company/:symbol", kind: "page", component: "StockDetailPage", parent: "main" },
  { key: "industry", path: "/industry", kind: "page", component: "IndustryPage", permission: "research:read", parent: "main" },
  { key: "industry-workbench", path: "/industry/:industryKey", kind: "page", component: "IndustryWorkbenchPage", permission: "research:read", parent: "main" },
  { key: "sentiment", path: "/sentiment", kind: "page", component: "SentimentPage", permission: "research:read", parent: "main" },
  { key: "admin-users", path: "/admin/users", kind: "page", component: "AdminUsersPage", permission: "users:manage", parent: "main" },
  { key: "change-password", path: "/change-password", kind: "page", component: "ChangePasswordPage", requiresAuth: true, parent: "main" },
  { key: "news", path: "/news", kind: "page", component: "NewsPage", requiresAuth: true, parent: "main" },
  { key: "news-announcements", path: "/news/announcements", kind: "page", component: "NewsPage", requiresAuth: true, parent: "main" },
  { key: "news-policy", path: "/news/policy", kind: "page", component: "NewsPage", requiresAuth: true, parent: "main" },
  { key: "news-research", path: "/news/research", kind: "page", component: "NewsPage", requiresAuth: true, parent: "main" },
  { key: "news-flash", path: "/news/flash", kind: "page", component: "NewsPage", requiresAuth: true, parent: "main" },
  { key: "news-dragon-tiger", path: "/news/dragon-tiger", kind: "page", component: "NewsPage", requiresAuth: true, parent: "main" },
  { key: "news-block-trades", path: "/news/block-trades", kind: "page", component: "NewsPage", requiresAuth: true, parent: "main" },
  { key: "macro", path: "/macro", kind: "page", component: "MacroPage", isPlaceholder: true, parent: "main" },
  { key: "valuegraph", path: "/valuegraph", kind: "page", component: "ValueGraphPage", isPlaceholder: true, parent: "main" },
  { key: "strategy", path: "/strategy", kind: "page", component: "StrategyPage", isPlaceholder: true, parent: "main" },
  { key: "risk", path: "/risk", kind: "page", component: "RiskPage", requiresAuth: true, parent: "main" },
  { key: "risk-positions", path: "/risk/positions", kind: "page", component: "RiskPage", requiresAuth: true, parent: "main" },
  { key: "risk-portfolio", path: "/risk/portfolio", kind: "page", component: "RiskPage", requiresAuth: true, parent: "main" },
  { key: "risk-systemic", path: "/risk/systemic", kind: "page", component: "RiskPage", requiresAuth: true, parent: "main" },
  { key: "risk-rules", path: "/risk/rules", kind: "page", component: "RiskPage", requiresAuth: true, parent: "main" },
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

export const NEWS_MODULE_TREE: NavNode[] = [
  { key: "news-brief", title: "今日要闻台", path: "/news" },
  {
    key: "news-announcements",
    title: "上市公司公告",
    children: [
      { key: "news-ann-all", title: "全部公告", path: "/news/announcements" },
      { key: "news-ann-periodic", title: "定期报告", path: "/news/announcements?sub=periodic" },
      { key: "news-ann-adhoc", title: "临时公告", path: "/news/announcements?sub=adhoc" },
      { key: "news-ann-forecast", title: "业绩预告与快报", path: "/news/announcements?sub=forecast" },
      { key: "news-ann-inquiry", title: "问询函与回复", path: "/news/announcements?sub=inquiry" },
    ],
  },
  {
    key: "news-policy",
    title: "政府官媒政策",
    children: [
      { key: "news-pol-all", title: "全部政策", path: "/news/policy" },
      { key: "news-pol-central", title: "国务院及中央政策", path: "/news/policy?sub=central" },
      { key: "news-pol-ministry", title: "部委政策", path: "/news/policy?sub=ministry" },
      { key: "news-pol-local", title: "地方政府政策", path: "/news/policy?sub=local" },
      { key: "news-pol-regulatory", title: "监管动态与处罚", path: "/news/policy?sub=regulatory" },
    ],
  },
  {
    key: "news-research",
    title: "研究资讯",
    children: [
      { key: "news-res-broker", title: "券商研报", path: "/news/research?sub=broker" },
      { key: "news-res-assoc", title: "行业协会公告", path: "/news/research?sub=association" },
      { key: "news-res-third", title: "第三方研究机构", path: "/news/research?sub=third_party" },
    ],
  },
  {
    key: "news-market",
    title: "市场资讯",
    children: [
      { key: "news-mkt-flash", title: "财经新闻快讯", path: "/news/flash" },
      { key: "news-mkt-lhb", title: "龙虎榜数据", path: "/news/dragon-tiger" },
      { key: "news-mkt-block", title: "大宗交易", path: "/news/block-trades" },
    ],
  },
  {
    key: "news-personal",
    title: "我的追踪",
    children: [
      { key: "news-my-watch", title: "自选相关", path: "/news?scope=watchlist" },
      { key: "news-my-proc", title: "待深入", path: "/news?status=processed" },
      { key: "news-my-arch", title: "已归档", path: "/news?status=archived" },
    ],
  },
];

export const SENTIMENT_MODULE_TREE: NavNode[] = [
  {
    key: "sentiment-market",
    title: "全市场情绪",
    children: [
      { key: "sentiment-market-overview", title: "综合驾驶舱", path: "/sentiment" },
      { key: "sentiment-market-quant", title: "量化预警与回测", path: "/sentiment?view=quant" },
      { key: "sentiment-market-metrics", title: "全维指标明细", path: "/sentiment?view=metrics" },
    ],
  },
  { key: "sentiment-sector", title: "行业板块情绪", path: "/sentiment?scope=sector" },
  { key: "sentiment-stock", title: "个股情绪博弈", path: "/sentiment?scope=stock" },
];

export const RISK_MODULE_TREE: NavNode[] = [
  { key: "risk-overview", title: "风控驾驶舱", path: "/risk" },
  { key: "risk-positions", title: "个股防线台账", path: "/risk/positions" },
  { key: "risk-portfolio", title: "组合暴露与压测", path: "/risk/portfolio" },
  { key: "risk-systemic", title: "系统性风险预案", path: "/risk/systemic" },
  { key: "risk-rules", title: "规则引擎与审计", path: "/risk/rules" },
];
