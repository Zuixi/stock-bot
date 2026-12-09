import { Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Grid } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchContentNavSummary } from "@/shared/api/content";
import { NewsBriefingView } from "@/features/content/NewsBriefingView";
import { NewsFeedWorkspace } from "@/features/content/NewsFeedWorkspace";
import { NewsDragonTigerView } from "@/features/content/NewsDragonTigerView";
import { NewsBlockTradesView } from "@/features/content/NewsBlockTradesView";
import "@/features/content/newsWorkbench.css";

const LEGACY_TAB_MAP: Record<string, string> = {
  announcements: "/news/announcements",
  policy: "/news/policy",
  research: "/news/research",
  flash: "/news/flash",
};

const MOBILE_CHANNELS = [
  { path: "/news", label: "要闻台" },
  { path: "/news/announcements", label: "公告" },
  { path: "/news/policy", label: "政策" },
  { path: "/news/research", label: "研报" },
  { path: "/news/flash", label: "快讯" },
  { path: "/news/dragon-tiger", label: "龙虎榜" },
  { path: "/news/block-trades", label: "大宗交易" },
] as const;

export default function NewsPage() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const screens = Grid.useBreakpoint();

  // Backward compatibility for legacy `?tab=...` links
  const legacyTab = pathname === "/news" ? searchParams.get("tab") : null;
  if (legacyTab && LEGACY_TAB_MAP[legacyTab]) {
    return <Navigate to={LEGACY_TAB_MAP[legacyTab]} replace />;
  }

  const navSummary = useQuery({
    queryKey: ["content-nav-summary"],
    queryFn: fetchContentNavSummary,
    staleTime: 60_000,
  });

  const watchCount = navSummary.data?.watchlist_hits;
  const sources = navSummary.data?.sources ?? [];

  const mobileBar = !screens.lg ? (
    <div
      style={{
        display: "flex",
        gap: 6,
        overflowX: "auto",
        paddingBottom: 10,
        marginBottom: 8,
        borderBottom: "1px solid var(--border)",
      }}
    >
      {MOBILE_CHANNELS.map((ch) => (
        <button
          key={ch.path}
          type="button"
          className={`nw-chip-btn ${pathname === ch.path ? "nw-chip-btn--active" : ""}`}
          onClick={() => navigate(ch.path)}
        >
          {ch.label}
        </button>
      ))}
    </div>
  ) : null;

  let body: React.ReactNode;
  if (pathname === "/news/announcements") {
    body = (
      <NewsFeedWorkspace
        channel="announcements"
        title="上市公司公告 · 法定信披流"
        subtitle="覆盖定期报告（主营收入/利润 PIT 对齐）、临时公告（回购/增减持/分红/并购）、业绩预告与快报、监管问询函与回复。"
        watchCount={watchCount}
        sources={sources}
      />
    );
  } else if (pathname === "/news/policy") {
    body = (
      <NewsFeedWorkspace
        channel="policy"
        title="政府官媒政策资讯"
        subtitle="按国务院及中央政策、部委政策、地方政府政策、监管动态与处罚四级分类追踪宏观与产业催化。"
        watchCount={watchCount}
        sources={sources}
        unwiredHint="政府官媒政策采集源待接入（结构化频道、层级筛选与申万行业映射接口已就绪，不伪造示例数据）。"
      />
    );
  } else if (pathname === "/news/research") {
    body = (
      <NewsFeedWorkspace
        channel="research"
        title="研究资讯 · 有效卖方与行业研究"
        subtitle="默认过滤重复 / 无量化字段 / 行业不相关条目；展示评级变动、目标价隐含空间与 3 年 EPS/PE 预测，支持行业协会与第三方机构报告扩展。"
        watchCount={watchCount}
        sources={sources}
        unwiredHint="该研究子类采集源待接入（券商研报已全量上线，可切回「券商研报」或「全部研究」查看）。"
      />
    );
  } else if (pathname === "/news/flash") {
    body = (
      <NewsFeedWorkspace
        channel="flash"
        title="市场资讯 · 7×24 财经新闻快讯"
        subtitle="分钟级盘面电报流，支持关联股票实时涨跌幅胶囊与自选过滤。"
        watchCount={watchCount}
        sources={sources}
        unwiredHint="7×24 财经快讯采集源待接入（同模块下的「龙虎榜数据」与「大宗交易」已接真数据，可直接切换查看）。"
      />
    );
  } else if (pathname === "/news/dragon-tiger") {
    body = <NewsDragonTigerView />;
  } else if (pathname === "/news/block-trades") {
    body = <NewsBlockTradesView />;
  } else if (searchParams.get("scope") || searchParams.get("status")) {
    body = (
      <NewsFeedWorkspace
        channel="all"
        title="我的资讯追踪"
        subtitle="按自选股命中或个人处理态（待深入 / 已归档 / 未读）集中处理高优先级投研信息。"
        watchCount={watchCount}
        sources={sources}
      />
    );
  } else {
    body = <NewsBriefingView />;
  }

  return (
    <>
      {mobileBar}
      {body}
    </>
  );
}
