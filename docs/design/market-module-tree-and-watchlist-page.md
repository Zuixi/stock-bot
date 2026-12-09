# 市场模块树与自选两级 surface（概念板块一等浏览面）

> 状态：**已实施**（2026-11-18 owner 拍板方案 A；同日落地并验收，实施计划与证据见 [plans/2026-11-18-market-module-tree-and-watchlist-page.md](../../plans/2026-11-18-market-module-tree-and-watchlist-page.md)）。
> 触发：用户报告「hot-sectors/concept 没有独立 page、概念只能从单个标的概念点进」「用户收藏的标的无独立页面」。
> 本文只定 IA/前端形态与**门禁契约联动**；零后端改动（§6）。板块指数 K 线 / 催化剂新闻 / 多自选清单 / 自选动态 / 提醒是后续切片（§8）。

---

## 0. 现状核查（证据，2026-11-18）

用户的前提 1 不成立，但指向的问题真实；前提 2 成立且比表述更糟：

1. **概念板块页面已存在**，共两个，且数据不缺：
   - 列表页 `/market/hot-sectors/concept`（`pages/market-hot-sectors`）：涨跌幅 / 主力净额 / 上涨·平盘·下跌家数 / 领涨股 Tag、搜索、排序、分页（总数用信封 `total`）；
   - 详情页 `/market/concept/:boardCode`（`pages/market-concept`）：KPI、连板梯队（`LimitUpLadder`）、成分股表、PIT 成分口径披露；
   - `/api/v1/concepts` 已下发 `up/flat/down_count`、`leaders`、`main_net_inflow/ratio` —— 东财级概念榜的数据面已齐。
2. **真实缺口是 IA 层的"家"**：顶栏 10 个一级导航平铺（`NAV_ROOTS.length === 10` 被 `check:routes` 断言），`/market` 下全部子页（全球 / 行业树 / 板块中心 / 热力图 / 排行 / 监管雷达 / 数据版图 / 概念榜）**只能靠页内散链到达**。概念榜入口 = `/market` 热门板块卡（切"概念"→ 查看全部，2 跳）或个股详情概念标签——所以体感是"只能从个股进"。
3. **自选无独立 surface**：`/me?tab=watchlist` 只是工作台 5 tab 之一；IA §5.1 规划的顶栏「★自选」全局抽屉**从未实现**（`MainLayout` 右侧只有搜索/主题/账号菜单）；`UserMenu` 里连 `/me` 的链接都没有——自选目前只能靠 URL 或页内跳转到达。

## 1. 对标结论

| 产品 | 板块/概念 | 自选 |
|---|---|---|
| 东方财富 | 行情→板块中心：概念/行业/地域平级榜单（涨跌家数·领涨股·换手），详情=板块指数 K 线+资金流+成分+新闻 | 全局可达 |
| 同花顺 | 概念（题材）一等浏览面：榜单+催化剂+龙头梯队 | 多分组自选 |
| moomoo/Futu | 市场→板块排行+领涨股 | **两级**：全局星标 peek + 多分组工作台 |
| 雪球 | — | **两级**：顶栏 peek + 独立自选页（分组/自定义列/动态） |
| TradingView | Sector 树+screener 常驻导航 | 侧栏常驻 watchlist+多清单 |

两条设计公理：**板块是市场域一等浏览面**（专属导航位+榜单+详情，不藏个股里）；**自选是两级 surface**（随手 peek + 完整工作台，缺一级都不完整）。

## 2. 裁定记录（2026-11-18，owner）

- 总体：**方案 A**（入口归位+概念榜原地升级+自选两级化，~纯前端）；
- `/market` 子页入口形态：**左侧模块树**（IA §5.1 规划的第三层；owner 否决过的是"一级导航进侧栏"与"一级入口收进下拉"，均非本物）；
- 自选形态：**顶栏★自选抽屉 + `/watchlist` 独立页**（雪球/moomoo 双层模式；`/me?tab=watchlist` 保留）。

## 3. 设计

### 3.1 `/market` 模块左树（IA §5.1 第三层兑现）

- **payload 位置**：`route-manifest.ts` 导出 `MARKET_MODULE_TREE: NavNode[]`。理由：树是路由契约的一部分（每个节点 `path` 必须命中已声明路由，历史先例即 Phase 1 的 `MODULE_TREES`）；且 `features/nav` 有"零业务知识"grep 门禁，payload 不得进该目录。
- **树形（8 个顶层节点 / 10 个叶子 path；`check:routes` 机械校验每个叶子命中已声明路由）**：

| 节点 | path |
|---|---|
| 行情总览 | `/market` |
| 申万行业 | `/market/industry` |
| 板块中心（分组） | —（children 如下） |
| ├ 行业板块 | `/market/hot-sectors/industry` |
| ├ **概念板块** | `/market/hot-sectors/concept` |
| └ 地域板块 | `/market/hot-sectors/region` |
| 热力图 | `/market/heatmap` |
| A股排行 | `/market/rankings/<RANKING_BOARD_TABS[0].key>`（import 取值，不重复写 key 字面量） |
| 监管雷达 | `/market/regulatory` |
| 全球市场 | `/market/global` |
| 数据版图 | `/market/data-sources` |

- **挂载**：`MainLayout` 以 `useLocation` 判 `pathname.startsWith("/market")` 决定传 `MARKET_MODULE_TREE` 还是 `[]`；`ModuleSideNav` 契约不变（空数组 ⇒ 整块不渲染，非 `/market` 页维持现状两层）。高亮用既有 `matchActiveKey` 最长前缀。
- **响应式（2026-12-09 修订）**：≥1200（`xl`，覆盖 1280/1440/1512/1536/1920 主流屏幕）展开 `216px`；992–1199（`lg–xl`）折叠为 `64px` 图标档（全模块树补齐一级图标，折叠态隔离 `openKeys` 杜绝子菜单弹窗堆叠）；<992 整块不渲染；同时提供底部折叠/展开开关并持久化用户偏好，`/market/global` 筛选栏与宽表容器全宽自滚不横向溢出。

### 3.2 板块中心（hot-sectors 页原地升格）

- 路由、语义、`?board=` 查询**零变化**（Ruling 30：原地保留）。仅文案：Card 标题与面包屑「A股热门板块」→「板块中心」，`Segmented` 三分类即子视图。`/market` 首页的热门板块入口卡文案不动。

### 3.3 概念详情页「板块趋势」卡（零后端）

- 位置：`/market/concept/:boardCode` 详情页成分股表旁新增 SectionCard「板块趋势（近 60 个交易日）」。
- 数据：`GET /api/v1/market/sector-trends?dimension=concept&days=60&top_n=50`（读时计算+Redis 300s，已存在）。
- 展示：当前板块若在 `boards[]` 内 → 连续上榜天数、连续净流入/流出天数、龙头更替次数、涨停家数序列 sparkline；窗口口径三件套（`window.days`/`observed_days`/`samples`）与 `missing_days` 如实披露（完整日闸门：poll-only 日不冒充完整日）；`attribution=point_in_time` 进口径行。
- 当前板块不在 Top-50 → 显式文案「该板块近 60 日未进资金流 Top-50，暂无趋势画像」，**不放宽 top_n 硬凑、不伪造**。

### 3.4 自选两级 surface

**① 顶栏★自选抽屉（IA §3 规划兑现，首次实现）**

- `MainLayout` 右工具区（`ThemeToggle` 前）加 `StarOutlined` + `Badge(count)`；count 与 `/me` tab 角标同源（`fetchTriageBadge` 的 `triageHitCount`），取不到不显示数字。
- 抽屉内容：紧凑自选列表（现价/涨跌幅/移除；行点击 → `/company/:symbol`）+ 底部两入口「进入自选页 `/watchlist`」「今日体检 `/me?tab=triage`」。
- 登录态：沿用 `useWatchlistStore`（本地持久化 + 登录自动合并的既有语义不动）；未登录可见/可管本地自选，底部给登录引导。

**② `/watchlist` 独立工作台页**

- 新 `frontend/src/pages/watchlist/index.tsx`：`WatchlistPanel`（标题「我的自选（N）」+ 清空 + 表，**原样复用**）+ 标签速览卡（`TagsOverview` 复用）+ 「今日体检」入口卡（命中数 + 跳 `/me?tab=triage`）。
- `/me?tab=watchlist` 行为**逐字不变**（Ruling 31；e2e `userIsolation` 断言「我的自选（N）」继续成立）。

**③ `/me` 可达性**：`UserMenu` 加「我的工作台」菜单项（→ `/me`），修 `/me` 顶栏不可达。

## 4. 路由与契约联动（缺一即 `check:routes` 红）

| 文件 | 改动 | 校验方 |
|---|---|---|
| `app/router/route-manifest.ts` | 删 `legacy-watchlist` redirect 条目；加 `watchlist` page 条目（`requiresAuth`）；导出 `MARKET_MODULE_TREE` | check-routes 断言 1/5/6 |
| `app/router/route-elements.tsx` | PAGES 注册 `WatchlistPage`（保持单行 `Key: lazy(...)` 格式，探针契约） | check-routes PAGES/目录探针 |
| `frontend/scripts/check-routes.mjs` | `REDIRECTS` 删 `/watchlist`（8→7）；`NEW_S1_ROUTES` 增 `/watchlist`（计数 +1）；`FORBIDDEN_LITERALS` 移除 `"/watchlist"`（升回真页面后站内链接合法） | 自身 |
| `docs/design/ia-investment-research-platform.md` | §4 旧表删 `/watchlist` 行（表头"15 条"同步 14）；净效果块「自选/标签 3 条」组 → 2 条、`合计 1+2+2+3=8` → `1+2+2+2=7`、契约段「8 条 redirect、7 条保留」→「7 条 redirect、7 条保留」；归属表第 7 行"服务的旧路由"去掉 `/watchlist`；S1.x 登记表加 `/watchlist` 行 + 计数行 9→10；§3 自选行改「抽屉 + `/watchlist` 独立页 + `/me` tab」 | check-routes 断言 8/8b（净效果块与合计行是**正则解析形状**，编辑须保持原格式） |
| `docs/architecture/frontend/ARCHITECTURE.md` | §6 `/watchlist` 行：kind=page、组件 `pages/watchlist`、鉴权=登录即可 | check-routes 断言 9（双向比对） |
| `docs/features.md` | 「自选股」行补独立页+抽屉；「热门板块与情绪」行补板块中心与左树入口 | `doc_gate.sh` |
| `docs/Changelog.md` | 补记 | CI docs-consistency |
| `frontend/e2e/` | 新用例见 §7 | CI e2e |

## 5. 权限与公开性

- `/watchlist` 登录即可——与原 redirect 目标 `/me?tab=watchlist` 姿态一致（原 redirect 本就经 `RequireAuth`），**不放宽不收紧**；
- 抽屉对未登录开放（本地 store，不触后端）；
- `/market/**` 维持公开免登录（ADR 0008）；不新增任何 scope。

## 6. 数据与口径（零新端点 / 零新表 / 零后端改动）

消费既有端点：`/api/v1/watchlists*`（列表/增删）、`/api/v1/watchlists/triage`（角标与体检卡）、`/api/v1/tags`（标签速览）、`/api/v1/market/sector-trends?dimension=concept`（趋势卡）。

## 7. 测试与验收

- `npm run check:routes` 全绿（含断言 8/8b/9 的数字与成员同步）；`npx tsc --noEmit`。
- e2e 新增：a) `/market` 左树 8 项且非 `/market` 页不渲染；b) 树内「概念板块」→ `/market/hot-sectors/concept` 且高亮正确；c) `/watchlist` 渲染「我的自选」、未登录给登录引导；d) 抽屉开合/增删/角标；e) `/me?tab=watchlist` 与 `userIsolation` 回归不动且绿。
- 用户验收：任意页 ≤2 跳可达概念榜；`/watchlist` 直达；顶栏可见★自选。

## 8. 非目标（后续切片，各自另立 plan）

板块指数 K 线 / 资金流序列图、催化剂与新闻聚合、多自选清单（分组后端）、自选动态 feed、价格提醒、`/calendar`、概念成分变更时间线 UI（`concept_member_changes` 数据已在，暴露归另一片）。

## 9. 风险与边界

- **内容列变窄 240px**：三档形态已定稿（§3.1 响应式行）；`marketLayout` 5-tab 与 `responsive` 四档 e2e 全绿（树在 layout 层，不在页内）。深链命中叶子的祖先分组经 `defaultOpenKeys` 默认展开（AntD 非受控 openKeys 只在挂载时生效，页内导航尊重用户手动开合）。
- **redirect 收回的兼容性**：外部旧链 `/watchlist` 从落到 `/me?tab=watchlist` 变为直达 `/watchlist`——同一组件同一 store，行为等价，无链接腐烂。
- **双入口同一状态**：`/watchlist` 页与 `/me?tab=watchlist` 共用 store/组件，单一真相仍是 URL+store，无状态分叉。
- **IA 净效果块解析形状**：断言 8 用正则抠 `> - **N 条**（…）：…——` 与 `> 合计 **a + b + c = N**`，编辑时保持形状（这是刻意的机械核对，不是装饰）。
- **零业务知识门禁**：`MARKET_MODULE_TREE` 落 `app/router`，不进 `features/nav`——该目录的关键词 grep 计数必须保持 0。
