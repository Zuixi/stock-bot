# 前端架构

> 当前态文档。历史上的空壳文件 `ARCHITERTURE.md`（2 行、拼写错误）已由本文件取代。

## 1. 技术栈

| 维度 | 选型 |
|---|---|
| 框架 | React 18 + TypeScript + Vite |
| UI | Ant Design 5 |
| 图表 | ECharts（`echarts-for-react`，统一封装在 `shared/ui/EChart.tsx`） |
| 数据获取 | TanStack React Query |
| 本地状态 | Zustand（持久化） |
| 路由 | react-router-dom（清单 `app/router/route-manifest.ts` 是唯一真相，`app/router/index.tsx` 由它生成 `<Route>`，页面全部 `lazy` + `Suspense`；见 §6） |
| 静态校验 | `tsc --noEmit` + `npm run check:design`（**不引入 eslint**，见 [ADR 0006](../../decisions/0006-no-eslint-tsc-as-static-check.md)） |
| 生产托管 | nginx（`frontend/Dockerfile` 的 runtime 阶段只打包 `dist/`） |

## 2. 目录结构（feature-sliced）

```
frontend/src/
├── app/            # 应用装配：router / layouts / theme（theme.ts + theme-context.tsx）
├── pages/<路由>/    # 路由级页面，只做编排（组合 features + shared），不含业务逻辑
├── features/<域>/   # 业务域：auth · company · concept · industry-research · journal · market · nav · provenance · search · sentiment · stock-detail · triage · watchlist
├── shared/
│   ├── api/        # 每个域一个 api 模块（market.ts / marketData.ts / limitUp.ts / industryResearch.ts …）
│   ├── ui/         # UI 原语：EChart · StateWrapper · DegradedNotice · FreshnessNote · NumberText · ChangeText · DataRow · SectionCard
│   ├── types/      # 共享类型
│   └── config/
└── ../scripts/      # 门禁脚本（在 frontend/scripts/，不在 src/ 下）：check-design-tokens.mjs 设计令牌（涨跌色对比度 + theme.ts ↔ theme.css 一致）· check-routes.mjs 路由清单 ↔ IA 文档 + 本文件 §6
```

边界约定：

- `pages/` **不写业务逻辑**，只做布局与数据装配
- 跨域复用一律上提 `shared/`；某个域独有的组件留在 `features/<域>/`，禁止跨 feature 直接 import（走 `shared/`）
- 新 UI 原语落 `shared/ui/`，不要在各页面重复实现同类封装

## 3. 数据获取约定

- 统一走 React Query；query key 的拆分见下
- **缓存键必须含数据自身的判据维度**：`as_of` 一定要进键，否则修补/换日/回灌后旧 payload 会以"新日期的旧数据"形态被服务
- **同一端点不同消费节奏要拆 key**：一个端点同时服务"常驻跟美股（300s）"与"A 股指数卡（30s、休市停）"时，共用 query key 会让慢节奏拖慢快节奏（`refetchInterval` 是每个 observer 各起定时器但共享同一份 data，"休市不轮询"会名存实亡）
- 后端返回的**信封对象**（`{ items, asOf, ... }`）保持普通对象形状；**不要用"给数组挂属性"捎带元数据**（`[...arr]` / `.filter` / `structuredClone` / `JSON.parse` 都会静默丢标签，且会破坏 React Query 的结构共享）。统一封装见 `shared/api/marketEnvelope.ts`

## 4. 展示与单位

- 数值展示统一走 `shared/ui/NumberText.tsx` / `ChangeText.tsx` / `DeltaText.tsx`，不要在页面里手写 `toFixed`
- 新增页面/组件手写 `toFixed(` 会被 `npm run check:data-display` 拦住（存量 54 个文件登记在
  `frontend/scripts/data-display-baseline.json`，基线只允许减少）
- 涨跌色与主题令牌集中在 `app/theme.ts` 与 `theme.css`，两者必须一致（`check:design` 机械校验，含 `bg-page`/`bg-panel` 上的对比度 ≥ 4.5）
- 数据陈旧要**显式标注**：`FreshnessNote.tsx` + 后端返回的 `stale_days` / `source_status`；`as_of` 必须描述返回数据本身，不能借用元数据表的 ingest 时间戳

## 5. 降级与错误

| 组件 | 用途 |
|---|---|
| `StateWrapper.tsx` | 统一的 loading / empty / error 三态 |
| `DegradedNotice.tsx` | 上游降级或部分数据缺失时的显式提示（**不要静默空白**） |
| `ErrorBoundary.tsx` | 渲染异常兜底 |
| `features/provenance/ProvenanceDrawer.tsx` | 数字溯源抽屉（P7）：值 → 口径版本 → 来源表/行数 → 批次 → 原始 JSONL → 质量/新鲜度；只在打开时请求 |
| `features/provenance/ProvenanceLink.tsx` | 溯源入口（独立小按钮，避免与数字上的跳转/十字光标抢事件） |
| `features/provenance/DataPoint.tsx` | `NumberText` + 溯源入口的组合（适用于数字是主角的位置） |

## 6. 路由一览

**权威来源**：[`frontend/src/app/router/route-manifest.ts`](../../../frontend/src/app/router/route-manifest.ts)（纯数据清单，**唯一真相**）。`app/router/index.tsx` 由清单**生成** `<Route>`，`app/router/route-elements.tsx` 承载懒加载注册表 / `RequireAuth` / 占位通告注入。下表与清单的一致性由 `npm run check:routes` 机械核对（路径集合双向 + `kind` + 组件与页面目录 + redirect 去向 + 权限口径），CI `frontend-lint` 与 `scripts/self_review.sh` 快检都会跑它。

| 路径 | kind | 组件 / 页面目录 / 去向 | 鉴权 | 说明 |
|---|---|---|---|---|
| `/` | page | `pages/landing`（`LandingPage`） | 公开 | 宣传页，独立布局（不套 `MainLayout`） |
| （无 path 的 `main` 外壳） | layout | `MainLayout` | — | 唯一 layout 路由；下表 `parent: "main"` 的行都嵌在它下面（顶栏/页脚由它渲染） |
| `/login` | page | `pages/login`（`LoginPage`） | 公开 | 登录页 |
| `/admin/users` | page | `pages/admin-users`（`AdminUsersPage`） | `users:manage` | 管理员控制台（PR #15）：开户（角色必选）· 停用/启用 · 角色替换 · 重置密码 · 审计检索。**入口在账户菜单 `UserMenu`，刻意不进顶栏 `NAV_ROOTS`**（IA §1 顶栏 = 10 个一级导航，`check-routes` 断言其条数） |
| `/change-password` | page | `pages/change-password`（`ChangePasswordPage`） | 需登录 | 强制首登改密页（PR #15）：**只要求登录、不加权限**——首次登录的用户尚无任何业务权限，加权限门禁会把必须改密的人挡在门外 |
| `/market` | page | `pages/market`（`MarketPage`） | 公开 | 行情台工作台：左侧分区导航（`?tab=overview|panorama|moneyflow|lifecycle|sentiment|dataface`，默认 `overview` 不写参数）+ 右侧**只挂载当前分区**（真过滤，非滚动定位）。改前六分区同页堆叠 ≈12 屏 / 42 卡同挂，改后单分区 2–5 屏；导航仍是 antd `Tabs`，`role=tab`/`aria-selected`/`[data-testid="market-tabs"]` 契约不变 |
| `/market/global` | page | `pages/market-global`（`MarketGlobalPage`） | 公开 | 全球市场与跨市场标的（S1.3）：按市场分组、五要素齐备；大宗商品/外汇只放「数据源待接入」占位 |
| `/market/industry` | page | `pages/market-category`（`CategoryPage`） | 公开 | 申万分类浏览（`/market/category` 的 redirect 目标） |
| `/market/industry/:level1Code` | page | `pages/market-industry-level2`（`IndustryLevel2Page`） | 公开 | 申万一级下钻 |
| `/market/industry/:level1Code/:level2Code` | page | `pages/market-industry-level3`（`IndustryLevel3Page`） | 公开 | 申万二级下钻 |
| `/market/industry/:level1Code/:level2Code/:level3Code` | page | `pages/market-industry-level4`（`IndustryLevel4Page`） | 公开 | 申万末级：某三级行业的成分股（**SCD2** 区间还原）+ 该节点 7 项行情聚合（S1.4） |
| `/market/heatmap` | page | `pages/market-heatmap`（`MarketHeatmapPage`） | 公开 | 市场/个股热力图（S1.5）：treemap、四分组（全市场/申万一级/概念/自选）、面积=市值或成交额可切换、颜色=涨跌幅；批量读路 `/api/v1/market/heatmap/treemap`；**不是任何 redirect 的目标**（Ruling 30） |
| `/market/rankings/:key` | page | `pages/market-rankings`（`MarketRankingsPage`） | 公开 | A股排行 7 榜（S1.6）：市值 / 股息率 / 月度涨幅 / 月度跌幅 / 半年利润 / 年利润 / ROE，各 100 强；口径三件事（交易日 / 财务期 / 样本范围）由后端 payload 下发；整行下钻 `/company/:symbol`。**不在 IA §4 表内**（S1.6 新增子路由，与 `/market/global`、`/market/heatmap` 同类） |
| `/market/data-sources` | page | `pages/market-data-sources`（`MarketDataSourcesPage`） | 公开 | 数据版图 / 数据来源（Phase 1 §W2.1，已在 IA §4「S1.x 新增路由」登记）：逐域覆盖率表 + 可自愈对账域状态 + 最近失败调度任务，消费只读巡检端点 `GET /api/v1/market/data-freshness`（`apply=false`，绝不触发回补）。原先钉在 `/market` 每个 Tab 底部的静态矩阵已由 `1efe65a` 移出工作台，前端设计整改 §0-E 裁定新家在市场域内 |
| `/market/sentiment/:metric` | page | `pages/market-sentiment-metric`（`MarketSentimentMetricPage`） | 公开 | 情绪指标详情（2026-10-18）：`/market` 短线情绪温度计 9 张卡各自的历史追踪（250 日序列 + P25/P50/P75 + 分布 + 连续天数 + 逐日表）；`:metric` ∈ `SENTIMENT_METRIC_KEYS`，未知值页面渲染 404；消费公开端点 `GET /api/v1/market/sentiment/metrics/{metric}`（读时计算，不物化） |
| `/market/regulatory` | page | `pages/market-regulatory`（`MarketRegulatoryPage`） | 公开 | 监管异动雷达（2026-10-20，IA §4「S1.x 新增路由」已登记）：交易所「连续 3 个交易日收盘价涨跌幅偏离值累计」价格口径——今日已达线 / 临近 / 明日触发价 + 近 10 日触发日；消费公开端点 `GET /api/v1/market/regulatory-anomalies`（读时计算、零新表、120s 缓存）；阈值/基准指数/失效场景由 payload 下发，前端不复制常量表 |
| `/market/index/:tsCode` | page | `pages/market-index`（`MarketIndexPage`） | 公开 | 指数详情（`/index/:tsCode` 的 redirect 目标） |
| `/market/hot-sectors/:category` | page | `pages/market-hot-sectors`（`MarketHotSectorsPage`） | 公开 | 热门板块与情绪；保留（Ruling 30 从 redirect 退回） |
| `/market/concept/:boardCode` | page | `pages/market-concept`（`ConceptBoardPage`） | 公开 | 概念板块；保留（Ruling 30 从 redirect 退回） |
| `/company` | page | `pages/company`（`CompanyPage`） | 公开 | 公司分析覆盖池与买方排雷筛选工作台：申万行业过滤、红线/盈利质量/解禁排雷芯片、多标的横向对比 Comps，消费 `/api/v1/companies/screener` 与 `/api/v1/companies/compare` |
| `/company/:symbol` | page | `pages/stock-detail`（`StockDetailPage`） | 公开 | 公司深度研判台（`/stock/:symbol` 的 redirect 目标）：1 总览（投行一页纸：红线雷达/行业KPI穿透/K线/九维速览）+ 左侧 9 维尽调目录（基本信息/风险红线/财务/估值/商业模式/竞争力/管理层/股东股权/事件驱动），消费 `/api/v1/companies/{symbol}/analysis` 与 `/statements` |
| `/industry` | page | `pages/industry`（`IndustryPage`） | `research:read` | 行业分析看板（`/research` 的 redirect 目标） |
| `/industry/:industryKey` | page | `pages/industry/workbench`（`IndustryWorkbenchPage`） | `research:read` | 行业投研工作台（`/research/:industryKey` 的 redirect 目标） |
| `/news` | page | `pages/news`（`NewsPage`） | 需登录 | 资讯中心 · 今日要闻台（Briefing 摘要 + 权威加权综合流 + 左树 `NEWS_MODULE_TREE` + 右侧验原与事件链面板） |
| `/news/announcements` | page | `pages/news`（`NewsPage`） | 需登录 | 资讯 · 上市公司公告（定期报告/临时公告/业绩预告与快报/问询函与回复） |
| `/news/policy` | page | `pages/news`（`NewsPage`） | 需登录 | 资讯 · 政府官媒政策资讯（中央/部委/地方/监管） |
| `/news/research` | page | `pages/news`（`NewsPage`） | 需登录 | 资讯 · 研究资讯（券商研报/行业协会/第三方机构，支持对比表与有效研报过滤） |
| `/news/flash` | page | `pages/news`（`NewsPage`） | 需登录 | 资讯 · 7×24 财经新闻快讯 |
| `/news/dragon-tiger` | page | `pages/news`（`NewsPage`） | 需登录 | 资讯 · 龙虎榜资金看板（净买额/占成交比/近3日资讯联动） |
| `/news/block-trades` | page | `pages/news`（`NewsPage`） | 需登录 | 资讯 · 大宗交易折溢价看板（同日聚合/折溢价率/机构接盘/高折价预警） |
| `/macro` | page（占位） | `pages/macro`（`MacroPage`） | 待定（当前无门禁） | 宏观分析；占位 |
| `/sentiment` | page | `pages/sentiment`（`SentimentPage`） | `research:read` | 情绪分析的深度读出台（S1.8–S1.13）：综合指数 hero（读新端点 `/api/v1/market/sentiment/composite`，明示「N/11 条腿 + 生效权重」）+ hero 下方近一年走势折线（`CompositeTrendChart`，读 `/api/v1/metrics/series`，NULL 日留断点不插值）+ 9 个模块面板（唯一模块表 `features/sentiment/moduleTable.ts` + 唯一渲染器 `SentimentModulePanel`）；⑧ 散户舆情与 ⑩ 情绪预警与预判按 spec 就地说明未落地。**权限**：IA §1 原列「待定」，该表「分区」列本就写「研究（只读）」，且本页消费受保护的 `/api/v1/metrics/*`（**实测匿名 401、普通交易员 403**）⇒ 取与同为研究层的 `/industry` **同一** `research:read`。曾试过只标 `requiresAuth`，结果是普通登录用户能进页面却读不到任何模块数据（只剩一张"读面未取到"的空表），故改为此值 |
| `/valuegraph` | page（占位） | `pages/valuegraph`（`ValueGraphPage`） | 待定（当前无门禁） | 价值网图谱；占位 |
| `/strategy` | page | `pages/strategy`（`StrategyPage`） | 公开（写入类接口受登录态保护） | 策略引擎 V2 极简工作台（策略规则漏斗手风琴 / 今日调仓与证据链抽屉 / PIT 样本内外回测与风控归因） |
| `/risk` | page | `pages/risk`（`RiskPage`） | 需登录 | 风险管理工作台 · 风控驾驶舱（四级回撤滑行道/VaR·CVaR/水下回撤曲线/待处置违规队列 + 左树 `RISK_MODULE_TREE`） |
| `/risk/positions` | page | `pages/risk`（`RiskPage`） | 需登录 | 风险管理 · 个股防线台账（三线合一止损标尺/红线与监管/MCR/DTL） |
| `/risk/portfolio` | page | `pages/risk`（`RiskPage`） | 需登录 | 风险管理 · 组合暴露与压测（事前 What-If 试算/申万行业集中度/相关性矩阵/情景压力测试） |
| `/risk/systemic` | page | `pages/risk`（`RiskPage`） | 需登录 | 风险管理 · 系统性风险预案（市场状态机/情绪流动性雷达/黑天鹅/分级 Playbook） |
| `/risk/rules` | page | `pages/risk`（`RiskPage`） | 需登录 | 风险管理 · 规则引擎与审计（集中度·回撤·止损阈值配置/90日人工豁免违纪成本台账） |
| `/trade` | page（占位） | `pages/trade`（`TradePage`） | 待定（当前无门禁） | 交易执行；占位 |
| `/search` | page（占位） | `pages/search`（`SearchPage`） | 待定（当前无门禁） | 顶栏全局搜索目标页（`?q=`）；占位，非 redirect |
| `/me` | page | `pages/me`（`MePage`） | 需登录 | 我的：`?tab=watchlist`（自选）/ `?tab=tags&name=`（标签） |
| `/market/category` | redirect | → `/market/industry` | 公开 | 旧路由（`<Navigate replace>`），下同 |
| `/index/:tsCode` | redirect | → `/market/index/:tsCode` | 公开 | 旧路由 |
| `/stock/:symbol` | redirect | → `/company/:symbol` | 公开 | 旧路由 |
| `/research` | redirect | → `/industry` | 公开 | 旧路由；目标路由自身兑现 `research:read` |
| `/research/:industryKey` | redirect | → `/industry/:industryKey` | 公开 | 旧路由；目标路由自身兑现 `research:read` |
| `/watchlist` | page | `pages/watchlist`（`WatchlistPage`） | 需登录（登录即可） | 自选独立工作台页（redirect 升回真页面）：清单 + 体检入口 + 标签速览；`/me?tab=watchlist` 保留渲染同一面板（Ruling 31） |
| `/tags` | redirect | → `/me?tab=tags` | 公开 | 旧路由；目标路由自身兑现「需登录」 |
| `/tags/:tagName` | redirect | → `/me?tab=tags&name=:tagName` | 公开 | 旧路由；`tagName` 由 `RedirectTo` 转义后拼进 query |

以 [`route-manifest.ts`](../../../frontend/src/app/router/route-manifest.ts) 为准；上表与它不一致时以代码为准并修正本表。十条一级导航的可见性三态（口径见 [ADR 0008](../../decisions/0008-research-read-requires-permission.md) 与 [`design/ia-investment-research-platform.md`](../../design/ia-investment-research-platform.md) §1）由清单的 `requiresAuth` / `permission` 字段承载，本表不新增任何 scope。

## 7. 与网关的关系

生产/本地经 gateway 访问（`/`→frontend、`/api`→api、`/auth`→auth-service）。前端**不接触任何 token**：凭据在 HttpOnly Cookie 中，非幂等请求需带 CSRF 令牌（见 [`../../decisions/0002-split-auth-service-and-forward-auth.md`](../../decisions/0002-split-auth-service-and-forward-auth.md) 与 [`../authentication-and-gateway.md`](../authentication-and-gateway.md)）。

直连 `:8000` 不走网关 ⇒ 没有身份上下文，需要登录态的功能必须在网关下验证。
