import { Badge, Button, Grid, Layout, Typography } from "antd";
import {
  BarChartOutlined,
  FundOutlined,
  ReadOutlined,
  BankOutlined,
  GlobalOutlined,
  DashboardOutlined,
  DeploymentUnitOutlined,
  ExperimentOutlined,
  SafetyCertificateOutlined,
  StarOutlined,
  SwapOutlined,
} from "@ant-design/icons";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { SearchBar } from "@/features/search/components/SearchBar";
import { UserMenu, useAuthStore } from "@/features/auth";
import { ThemeToggle } from "@/shared/ui";
import { ModuleSideNav, NavTree, matchActiveKey } from "@/features/nav";
import type { NavItem, NavNode, NavVisibility } from "@/features/nav";
import { WatchlistDrawer } from "@/features/watchlist/components/WatchlistDrawer";
import { fetchTriageBadge, triageHitCount } from "@/shared/api/triage";
import { useQuery } from "@tanstack/react-query";
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { MARKET_MODULE_TREE, NAV_ROOTS } from "@/app/router/route-manifest";

const { Header, Content, Footer } = Layout;

/**
 * 顶栏 10 个一级导航的**展示层配置**（图标 + 可见性）。
 *
 * 导航的 **path 与标题不在这里**——它们是路由契约的一部分，唯一真相在
 * `@/app/router/route-manifest` 的 `NAV_ROOTS`（门禁 `npm run check:routes` 直接核对那份数据，
 * 与生成 `<Route>` 的是同一份，故"顶栏少一个导航""标题被改"都能被机械发现）。
 *
 * 权限可见性三态照抄 IA 文档 §1（口径来源 ADR 0008），**不新增任何 scope**：
 * - `public`        —— 市场 `/market`（含全部子路由）、公司分析 `/company`
 * - `permission`    —— 行业分析 `/industry` 与情绪分析 `/sentiment`，沿用既有 `research:read`
 * - `authenticated` —— 其余 6 个（资讯/宏观/价值网/策略/风险/交易）：后端尚不存在，
 *                      按裁定「对已登录用户可见 + 不加门禁」，写死权限名就是假契约
 *
 * ⚠️ `/sentiment` 曾经写成 `authenticated`，而它的路由守卫要 `research:read` —— 结果是
 * **普通登录用户看得到入口、点进去撞 403**。可见性必须与清单里的 `permission` 一致。
 */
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

/** 由清单的 `NAV_ROOTS`（path + 标题）+ 上表的图标/可见性合成顶栏数据。
 *
 *  ⚠️ **顶栏不渲染图标**（`nav.icon` 留空）——这是**实测的空间预算结论，不是忘了加**：
 *  顶栏在 1440 下的固定开销 ≈ 品牌 112 + 搜索 220 + 工具 100 + 间距/内边距 ~170 = **~600px**；
 *  10 个**带图标**的导航项 ≈ **900px** ⇒ 合计 ~1500 > 1440 ⇒ **必然折进 `...`**
 *  （实测带图标时 @1440 只见 8 项、@1280 只见 6 项——而「情绪分析」正是第 6 项，
 *   owner 报的"这个 page 像消失了"就出在这里）。
 *  去掉图标后 10 项 ≈ **600px** ⇒ 合计 ~1200 ≤ 1280 ⇒ **1280/1440 下 10 项全可见**。
 *  `NAV_PRESENTATION.icon` 数据仍保留（供将来侧栏/抽屉等形态复用），只是顶栏不用。
 *  若要恢复顶栏图标：必须同时接受"窄屏折进 `...`"——两者不可兼得，上表就是预算。 */
const TOP_NAV: NavItem[] = NAV_ROOTS.map((nav) => {
  const presentation = NAV_PRESENTATION[nav.path];
  if (!presentation) {
    // 清单加了导航但忘了配图标/可见性：显式抛错，不静默用一个默认值掩盖
    throw new Error(`NAV_ROOTS 里的 ${nav.path} 缺少 NAV_PRESENTATION 配置`);
  }
  return {
    nav: { key: nav.path, title: nav.title, path: nav.path },
    visibility: presentation.visibility,
  };
});

/**
 * 非模块页的树 payload：空数组 → 左侧树整块不渲染（`ModuleSideNav` 的契约，两层布局保持现状）。
 * 提到模块级常量是为了**引用稳定**——每次渲染新建 `[]` 会让 `useMemo` / 子组件的
 * 依赖判断失去意义。
 */
const EMPTY_TREE: NavNode[] = [];

export function MainLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { hasPermission } = useAuthStore();
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const [drawerOpen, setDrawerOpen] = useState(false);
  // 左树三档形态的断点来源（lg=992 / xl=1200；SSR 无关，Vite SPA 直挂）
  const screens = Grid.useBreakpoint();

  const visible = useCallback(
    (visibility: NavVisibility) => {
      switch (visibility.kind) {
        case "public":
          return true;
        case "authenticated":
          return isAuthenticated;
        case "permission":
          // 沿用既有口径（docs/decisions/0008）：无权者不展示入口，点了也只会撞 403
          return hasPermission(visibility.permission);
      }
    },
    [hasPermission, isAuthenticated]
  );

  const navNodes = useMemo(
    () => TOP_NAV.filter((item) => visible(item.visibility)).map((item) => item.nav),
    [visible]
  );

  /**
   * 按路径选模块左树：**只有** `/market/**` 有模块树（IA §5.1 第三层的兑现，2026-11-18），
   * 其余路由给 `EMPTY_TREE` ⇒ `ModuleSideNav` 整块不渲染，布局回到既有的两层。
   * 设计出处：`docs/design/market-module-tree-and-watchlist-page.md` §3.1。
   * payload 的唯一真相在 `route-manifest`（每个叶子 `path` 必须是已声明路由），
   * 本文件不自己编树——`features/nav` 有「零业务知识」门禁，也不得承接业务节点。
   */
  const moduleTree = useMemo(
    () =>
      location.pathname === "/market" || location.pathname.startsWith("/market/")
        ? MARKET_MODULE_TREE
        : EMPTY_TREE,
    [location.pathname]
  );

  /**
   * 默认展开「命中叶子」所在的各级分组（深链/刷新进 `/market/hot-sectors/concept` 时，
   * 选中的「概念板块」叶子必须直接可见——否则父级只显示「板块中心」被高亮，用户要再点
   * 一次才能看到自己在哪）。只算**祖先链**，不替用户改手动开合：`defaultOpenKeys` 只在
   * `Menu` 挂载时生效（AntD 非受控 openKeys），树随 `ModuleSideNav` 出现/消失而挂载——
   * 从非 `/market` 页进入时按当下路径展开，页内导航则完全尊重用户自己的开合。
   */
  const moduleDefaultOpenKeys = useMemo(() => {
    const activeKey = matchActiveKey(moduleTree, location.pathname);
    if (!activeKey) return undefined;
    const ancestors: string[] = [];
    const walk = (list: NavNode[], trail: string[]): boolean =>
      list.some((node) => {
        if (node.key === activeKey) {
          ancestors.push(...trail);
          return true;
        }
        return node.children?.length ? walk(node.children, [...trail, node.key]) : false;
      });
    return walk(moduleTree, []) && ancestors.length ? ancestors : undefined;
  }, [moduleTree, location.pathname]);

  /**
   * 顶栏「★自选」角标：今日体检命中数（复用 `["triage"]` 读面，与 `/me` 页同源同一份数据）。
   * `enabled: isAuthenticated` 是硬要求——公开页（`/market`、`/company`）对匿名用户
   * 必然 401，无条件发请求只会刷出一串注定失败的调用。
   */
  const triageBadgeQuery = useQuery({
    queryKey: ["triage"],
    queryFn: fetchTriageBadge,
    enabled: isAuthenticated,
    staleTime: 30_000,
    retry: false,
  });
  const triageHits = triageHitCount(triageBadgeQuery.data);

  return (
    /* App-shell（2026-11-18 owner 裁定：业界标准 Flexbox + 视口高度）——**滚动只发生在
       main panel 内部，根容器/body 永不滚动**：根 `100dvh + overflow:hidden`；Header 固定高；
       行区 `flex:1 + minHeight:0`；`Content` 是唯一滚动容器（`overflowY:auto`）。侧栏因此天然
       钉死（根本不在滚动上下文里）——此前 sticky 方案治标，滚动上下文仍失控在 body 层。 */
    <Layout style={{ height: "100dvh", background: "var(--bg-page)", overflow: "hidden" }}>
      <Header
        style={{
          display: "flex",
          alignItems: "center",
          gap: 20,
          padding: "0 24px",
          borderBottom: "1px solid var(--border)",
          zIndex: 100,
          background: "var(--bg-panel)",
        }}
      >
        <Typography.Title
          level={4}
          style={{ margin: 0, whiteSpace: "nowrap", color: "var(--accent)", cursor: "pointer" }}
          onClick={() => navigate("/market")}
        >
          StockBot
        </Typography.Title>
        {/* 全局搜索（IA §3）：**放在品牌与导航之间** —— 这样导航被推到右侧（owner 要求"靠右"），
            搜索同时成为顶栏里最宽的单个控件（对标竞品的同一布局：logo → 搜索 → 导航 → 工具 → 头像）。
            为什么不能靠"导航外壳 justify-end"实现靠右：AntD 的横向 Menu 会**折叠到恰好填满**
            自己的容器（实测 8 项 + `...` 正好铺满 904px、余量 <5px），所以 `flex-end` 无空间可推。
            搜索吃掉伸缩空间后，导航自然落在右侧。 */}
        <div style={{ flex: "0 1 220px", minWidth: 0, maxWidth: 560, display: "flex" }}>
          <SearchBar />
        </div>
        {/* 一级导航（IA §1 的 10 个目的地，平铺）。
            ⚠️ 外壳带 `data-testid="primary-nav"`：`e2e/nav.spec.ts` 以它为作用域断言导航项。
            该 testid 与 `data-nav-label` 是 **E2E 契约锚点**，换布局形态时必须保留，
            否则断言会从"查可见性"退化成"找不到锚点"。
            历史：设计整改 Phase 1 曾按 §0-A 裁定 A1 把导航移入左侧图标栏，owner 实测后
            **否决 A1、要求保持顶栏**；P0 又曾收敛为「4 平铺 + 2 分组」，owner 实测后
            「情绪分析」等入口在下拉里**看起来像页面消失了** ⇒ **回退为 10 项平铺**
            （宁可窄屏折进 `...`，也不把入口藏进下拉）。

            ⚠️ **Menu 必须保持 `flex: 1`（拉伸、有确定宽度）**：AntD 横向 Menu 用 `ResizeObserver`
            观察自身，若容器宽度按内容算且首次测量读到 ~0，它会把自己收缩成只剩 `...`
            并**永不恢复**（实测踩过两次：一次恒 130px、一次 1440 下 10 项只剩 1 项）。 */}
        <div
          data-testid="primary-nav"
          style={{ flex: "1 1 auto", minWidth: 0, display: "flex" }}
        >
          <NavTree
            nodes={navNodes}
            mode="horizontal"
            style={{
              flex: 1,
              minWidth: 0,
              border: "none",
              background: "transparent",
              // 项靠右：导航外壳拉伸后有富余（10 项 ≈600px vs 外壳 ≈858px），把项推到右端
              // ⇒ 品牌与首个导航项之间留出明显空白（"靠右"的可见判据）。
              // ⚠️ 不能靠"外壳 justify-end + Menu 内容宽度"实现：Menu 的容器宽若按内容算，
              //    它首次测量读到 ~0 会把自己收缩成只剩 `...` 且永不恢复（踩过两次）。
              justifyContent: "flex-end",
            }}
            data-testid="top-nav"
          />
        </div>
        {/* 右侧全局工具（IA §3）：自选 / 主题 / 用户菜单——搜索已在品牌与导航之间渲染（见上）。
            ⚠️ 不要在里再加一个 `<SearchBar />`：本轮就因"加了外壳却没删旧行"导致顶栏
            渲染出**两个**搜索框，各占 220px，把导航压成 664px（实测 @1440 只剩 7 项可见）。

            「★自选」放最左：它是**工具区的第一入口**（IA §3 规划的顶栏全局工具），
            用抽屉而不是跳页——当前页上下文不丢。有体检命中才包 `Badge`，否则是裸按钮
            （零命中还挂个「0」只会制造噪音，也容易被误读成"有提醒"）。 */}
        {triageHits != null && triageHits > 0 ? (
          <Badge count={triageHits} size="small">
            <Button
              type="text"
              icon={<StarOutlined />}
              aria-label="我的自选"
              data-testid="watchlist-drawer-trigger"
              onClick={() => setDrawerOpen(true)}
            />
          </Badge>
        ) : (
          <Button
            type="text"
            icon={<StarOutlined />}
            aria-label="我的自选"
            data-testid="watchlist-drawer-trigger"
            onClick={() => setDrawerOpen(true)}
          />
        )}
        <ThemeToggle />
        <UserMenu />
      </Header>

      {/* 行区吃掉视口剩余高（`minHeight:0` 是 flex 子项出滚动条的关键），自身不滚 */}
      <Layout style={{ flex: 1, minHeight: 0, overflow: "hidden" }}>
        {/* 三档形态（设计 §3.1，阈值以 e2e 实测定稿）：≥1600 展开 240px；992–1600 折叠成
            64px 图标档（实测 /market/global 的内容最小宽 1182px，1280 展开态会横向溢出
            142px ——「挤则默认收起」的截断宽度由此而来）；<992 整块不渲染——窄屏把宽度
            让给内容列，导航职责交回顶栏与页内链接。断点用 antd `Grid.useBreakpoint`
            （lg=992 / xxl=1600），与全站栅格同一套刻度。 */}
        {screens.lg ? (
          <ModuleSideNav nodes={moduleTree} defaultOpenKeys={moduleDefaultOpenKeys} collapsed={!screens.xxl} />
        ) : null}
        {/*
          内容列宽度（2026-11-18 owner 实看反馈：主流 sidebar + main panel 形态）：
          - **有模块树的页面（/market/**）内容直接铺满 main panel**——此前 `maxWidth:1400 +
            margin:0 auto` 在宽屏上把内容列居中悬浮（1920 屏两侧各空 ~140px），配合页内
            Card 边框看起来像"中间一张卡"，被 owner 判为丑。铺满后 Card 拉通整个面板宽。
          - 无树的页面（个股详情等长文页）**维持 1400 上限居中**：阅读行宽不受本次波及。
          条件取 `moduleTree.length`（而非 pathname 前缀）——单一真相已在 moduleTree 里。
        */}
        {/* **唯一滚动容器，永远满宽**（owner 实测 /news、/sentiment 等非市场页右侧大片死白
            后定稿）：app-shell 起滚动发生在 Content 内部，若把 `maxWidth:1400` 留在 Content
            本体，滚动容器本身被截窄——宽屏上容器右侧全是死白、滚动条悬在 1400 处而非窗口
            边（且 margin:0 auto 在改造中被吞后连居中都没有）。**1400 阅读上限 + 居中移到
            内层包装**：滚动条钉在窗口右缘，长文页内容照旧 1400 居中；市场页无包装直接铺满。
            `minWidth:0` 是 flex 子项出滚动条的要素；`overscrollBehavior:contain` 防滚到头
            链式带动外层；`overflowAnchor:none` 关 Chrome 滚动锚定——上方内容异步变高时
            浏览器会自调 scrollTop "稳住"可见区，坐标测量与用户滚动位置都会漂
            （marketLayout 高度平衡用例实测踩中）。页脚随内容滚（滚动流末尾）。 */}
        <Content
          style={{
            padding: moduleTree.length ? "16px 20px" : "16px 24px",
            width: "100%",
            minWidth: 0,
            overflowY: "auto",
            overscrollBehavior: "contain",
            overflowAnchor: "none",
          }}
        >
          <div style={moduleTree.length ? undefined : { maxWidth: 1400, margin: "0 auto" }}>
            <Outlet />
            <Footer style={{ textAlign: "center", color: "var(--text-secondary)", fontSize: 12 }}>
              本站数据仅供参考，不构成投资建议。StockBot ©{new Date().getFullYear()}
            </Footer>
          </div>
        </Content>
      </Layout>

      {/* 抽屉挂在 Layout 末：`open` 状态属于布局层，任何页面都能唤起（顶栏本就是全局的） */}
      <WatchlistDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} />
    </Layout>
  );
}
