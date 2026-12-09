# 功能清单

> 本表是**可执行契约**：每条都必须带"代码入口"，`scripts/doc_gate.sh` 会校验页面目录存在且被路由引用、API 前缀真实存在。删功能不同步删本表 ⇒ 门禁失败。
>
> 入口写法约定：页面 `frontend/src/pages/<dir>`；接口 `/api/v1/<prefix>`；业务域 `frontend/src/features/<domain>`。

## 行情与市场

| 功能 | 说明 | 代码入口 |
|---|---|---|
| 宣传首页 | 公开独立布局，登录 CTA | `frontend/src/pages/landing` |
| 行情台首页 | 指数卡、涨跌分布、榜单、板块、资金流、热门板块（免登录可用）；`/market/**` 左侧模块树（IA §5.1 第三层，2026-11-18） | `frontend/src/pages/market` · `frontend/src/features/market` · `/api/v1/market` |
| 指数详情 | 指数 K 线、SSE 指数快照与盘中序列（路由 `/market/index/:tsCode`，由 `/index/:tsCode` redirect） | `frontend/src/pages/market-index` · `/api/v1/market` |
| 申万行业浏览 | 申万一级/二级/三级树、下钻、行业表现；**末级成分股页**（`/market/industry/:level1Code/:level2Code/:level3Code`）带 7 项行情字段（K 线中位数/涨跌幅/换手率/成交量/量比/振幅/成交额）与 **SCD2 归属区间**（`effective_from`/`effective_to`，可按历史交易日还原成分） | `frontend/src/pages/market-category` · `frontend/src/pages/market-industry-level2` · `frontend/src/pages/market-industry-level3` · `frontend/src/pages/market-industry-level4` · `/api/v1/market` |
| 概念板块 | 板块列表、详情、成分股（成分以 `symbol` 为业务键）；`/market/concept/:boardCode` **保留**（Ruling 30） | `frontend/src/pages/market-concept` · `frontend/src/features/concept` · `/api/v1/concepts` |
| 热门板块与情绪 | 板块中心（原「A股热门板块」页，2026-11-18 文案同步；`/market` 左侧模块树是其一级入口，含行业 / 概念 / 地域）：涨停梯队、板块涨停、昨日涨停、情绪日历/盘中；`/market/hot-sectors/:category` **保留**（Ruling 30）。盘中口径（`?mode=intraday`）优先东财涨停池；**池不可用时回落到最近完整交易日**（不是"今天"——交易时段今天没有收盘价与涨跌停价，回落今天只会得到空快照），响应带 `intraday_fallback=true` 与回落日期标签，读路径不落库 | `frontend/src/pages/market-hot-sectors` · `frontend/src/shared/api/limitUp.ts` · `/api/v1/market` · `backend/app/services/limit_up_service.py` |
| 监管异动雷达 | 交易所「异常波动」价格口径（**读时计算、零新表**，120s 缓存）：连续 3 个交易日收盘价涨跌幅偏离值累计 ≥ 板块阈值（主板 20% / 主板 ST 12% / 创业板·科创板 30% / 北交所 40%）→ 已达线 / 临近（≥80% 阈值）/ 观察；列出今日涨停与连板梯队、`10 日 N 次` 与 `10/30 日累计` 严重异常命中、明日触发价（最近 2 日 + 明日，假设基准持平）；近 10 个交易日按「首次越过阈值日」回看；阈值/基准（上证综指/深证成指/创业板指/科创50/北证50）/失效场景由 payload 下发；**价格口径 + `turnover_only[]` 换手率旁路**（仅列价格未达线、3 日均换手 ≥ 前 5 日 30 倍且 3 日累计 ≥20% 的票；`daily_basic` 未更新时 `turnover_available=false`）；`?date=` 限最近 **250 个交易日**（越界 400），页面顶部日期选择器可切历史日（不轮询）。路由 `/market/regulatory` | `frontend/src/pages/market-regulatory` · `frontend/src/shared/api/regulatory.ts` · `/api/v1/market/regulatory-anomalies` · `backend/app/services/regulatory_anomaly.py`（纯计算） / `regulatory_anomaly_service.py` |
| 市场热力图 | 板块/概念热力图（Task 5 建占位路由 `/market/heatmap`，真实现归 S1.5；**不是任何 redirect 的目标**） | `frontend/src/pages/market-heatmap` · `/api/v1/market` |
| 市场面数据 | 北向、龙虎榜、大宗交易、解禁、回购、公告、板块与市场资金流、全球指数 | `/api/v1/market`（`market_data.py`）· `frontend/src/shared/api/marketData.ts` |
| 资讯 · 公告 | `/news` 的**公告 Tab**（四类内容里本期唯一有数据的一类；政策/快讯显式空态，不伪造）：行 = 标题（点原文新窗口）· 公司名/代码 · 披露时间 · 子类徽章（财报/重大事项/股本变动）· 已读/忽略；定期报告行展开显示结构化 `revenue`/`net_profit` 与 `period`，没有结构化数字显示 `—` + `missing_reason`（**不显示 0**）；口径：**只存链接**（`url` 是唯一原文入口，不落正文/PDF）、每条带 `source_span` 可回源复核、用户已读状态存 `user_content_state` 且与内容事实层分离 | `frontend/src/pages/news` · `frontend/src/features/content` · `/api/v1/content` · `backend/app/models/content.py` |
| 资讯 · 研报 | `/news` 的**研报 Tab**（Wave 2 Plan 2）：东财卖方研报结构化元数据（评级 / 评级变动 / 目标价 / EPS·PE 预测 / 行业）；默认只显示自动判定有效项（去重 / 有量化字段 / 行业相关），顶部开关「显示被过滤」→ `include_ineffective=true`，被过滤行带原因徽章；`core_view` 未接 LLM 时显式显示「核心观点未抽取」（不伪造）；口径：只存链接、`source_span.kind=structured` 指向列表接口字段 | `frontend/src/pages/news` · `frontend/src/features/content` · `/api/v1/content` · `backend/app/services/research_report_service.py` |
| 数据新鲜度 | 各表最新业务时间、缺口、上游状态（数据面健康度权威入口）；另附**只读巡检域覆盖率** `coverage`（逐域 `have_days` / `complete_days` / `cover_pct` / `missing_days`；分母 = **交易日**，取 `daily_quotes` ∪ `stock_price_limits` 并集、窗口末端锚定日历末日、测量窗为最近 30 自然日；`complete_days` 只认 `capture_kind='eod_full'` 的完整日，主源缺日被并集补上时 `degraded_trading_calendar=true`；缺失渲染 `--`）；2026-10-16 追加 `market_metrics`：派生指标（§S1.7–§S1.13）四条腿各自的落库点 / 落后交易日数 / 是否喂综合指数（这一族此前只由手工回补脚本写，正是「页面数据停更而行情在更新」的暴露面） | `/api/v1/market/data-freshness` |
| 情绪趋势与历史分位 | 读时计算（**不物化**，不新建表/队列/Job）：最近 `days`（默认 250，上限 500）个交易日情绪序列 + **仅 3 个**指标（`zt_count`/`broken_rate`/`promo_1to2`）的历史分位，**只用有效样本**（该字段当日 NULL 不进该字段样本、绝不计 0）；有效样本 <60 → `insufficient_history=true` 且 `percentile=null`（不给假分位）；无插值，端点值 p0/p100 可达 | `/api/v1/market/sentiment/trends` |
| 情绪指标历史追踪 | 温度计 **9 张卡各自可回放**：`GET /sentiment/metrics/{metric_key}` 读时计算（不物化、无新 Job）——序列 + 窗口统计（min/pXX/median/mean/std）+ 等宽 10 箱分布 + 连续同向天数 + `percentile_rank`（有效样本 <60 不给）+ 9 指标切换值；**小样本纪律**：样本型指标 `n<5` 的日子标 `low_sample`，原始值仍展示（空心点）但不进统计/分位/分布，比值类 `n≥5` 给 Wilson 95% 区间；**周期阶段**（PIT 250 日、规则见 [ADR 0022](./decisions/0022-sentiment-regime-and-sample-gate.md)）作为图背景带。详情页 `/market/sentiment/:metric` 支持 `?days=20|60|120|250`（默认 250），ECharts 画序列（P25/P50/P75 参考线）+ 分布 + 近 20 日折线（红/绿点=较前一日，逐日明细可折叠）；同页切换指标不重挂、不丢滚动位置。温度计卡片在**收盘口径**下可点（盘中不落库 ⇒ 不可点）。日表补 `yzt_avg_open_premium`/`yzt_n` 两列，历史行由只补 NULL 的脚本回填 | `/api/v1/market` · `frontend/src/pages/market-sentiment-metric` · `frontend/src/features/sentiment` |
| 情绪脉搏 | 温度计之前的**仪表带**（不是卡片）：左侧当前阶段 + 三个输入分位，右侧 4 张 small multiples（涨停家数/炸板率/最高板/1进2，共享时间轴、`echarts.connect` hover 联动），底部「情绪 vs 创业板指」同分位轴对比 + 连续背离段。`GET /sentiment/pulse?days=60&benchmark=399006.SZ` 读时计算（Redis 900s）：9 指标序列 + 阶段区段（PIT 250 日、持续 2 天平滑）+ 指数 5 日收益分位 + 背离；`20D/60D/120D/250D` 与基准写进 URL（`?pulse=60&bench=...`）。本地未落中证1000，基准仅创业板指/上证 | `/api/v1/market` · `frontend/src/features/market/components/SentimentPulse.tsx` · `frontend/src/features/sentiment/regimeStyle.ts` |
| A股全景 · 市场结构脉搏 | 五张今日卡升级为可回看结构面板：`GET /market/panorama?days=20|60|120|250` 读三张日表（广度/11 桶/申万一级），一次请求返回广度序列、最新 11 桶、31 行业 + 排名变化、结构四态（普涨/结构/普跌/抱团，广度+Top3 集中度+中位涨跌幅）、资金流 Top 与 `available_from`；前端仪表带 = 广度×集中度罗盘 + 4 个带 5 日 sparkline 的 KPI，不轮询、`keepPreviousData` 切范围不跳。涨跌分布加"较昨日/5 日上涨占比"；行业网格加今日涨跌角标；热力图可切今日/昨日（`GET /market/sectors?date=`）；资金流只认 `eod_full`（旧的是完整日，新的是盘中子集，不再混用）。回补脚本 `backend/scripts/backfill_market_panorama.py`（244 天/2,684 桶/7,564 行业行）+ 日终 job `market_panorama_daily`（Mon-Fri 17:25，纯本地派生、幂等、迟到补跑）；实测冷请求 20D 19ms/60D 21ms/120D 24ms/250D 31ms，缓存 4–6ms | `/api/v1/market/panorama` · `backend/app/services/market_panorama_service.py` · `backend/app/repositories/panorama_repo.py` · `frontend/src/features/market/components/MarketPanoramaPulse.tsx` · `frontend/src/shared/api/panorama.ts` |
| 市场情绪综合指数（hero + 走势图） | S1.13 合成指数：**只展示「各腿齐备到 T-1」的值**——读面取最新一个生效权重之和 ≥ `0.80`（发布闸门）的行；薄日**不发布值**（`value=null` + `missing_reason='below_publish_weight'`，参与集/逐腿分位/生效权重仍在 `extra`）；分位 = 尾部 1260 交易日有效样本的 nearest-rank（无插值，样本 <60 不给假分位）；新增 `expected_as_of` / `lag_trading_days` / `stale`（三态，`null` = 判不出，**不得**读成"新鲜"）；再加 `latest_withheld`（当日有行但没过闸门时的腿数/权重/缺腿与逐腿原因）——文案据此说"当日为什么不是它"，**不得**把日历期望日写成"已齐备日"（2026-10-19）。hero 下方**近一年走势折线**（`CompositeTrendChart`，平面面板非卡片）：走 S1.2 通用读面 `GET /api/v1/metrics/series?scope_key=market&metric_key=market_sentiment_composite&range=1y`（registry 驱动 + Redis 缓存，前端零统计）；NULL 日**留断点不插值**，tooltip 报 `missing_reason`（Ruling 61），末个有效点描点标值；读失败/窗口空/全 NULL 如实说暂不可得，不画空图。数据由**对账后置收敛器**日更（§S1.7–§S1.13，见 [ADR 0016](./decisions/0016-derived-metrics-converge.md)） | `/api/v1/market/sentiment/composite` · `/api/v1/metrics/series` · `frontend/src/pages/sentiment` · `frontend/src/features/sentiment` |
| 市场状态机 | 五态（冰点/修复/亢奋/退潮/中性）+ **3 日迟滞**（防抖动）；特征只用全历史可算的 5 项（成交额分位、涨跌家数比、截面中位涨跌幅、60 日新高占比、20 日实现波动）；离线产物给**转移矩阵**与**同态后续 5/20 日分布**（中位/最差 5%/样本数，`n<30` 只给 n）；读数一律与「中性」态同期对比（样本期漂移已在 `notes` 明示）；`/me?tab=triage` 顶部一行，接口失败整行不渲染 | `/api/v1/market/regime` · `backend/app/services/market_regime_service.py` · `frontend/src/features/triage/components/RegimeLine.tsx` |
| 板块趋势 | 读时计算（**不物化**）：窗口 = 以该维度快照最近日为右端、向前恰好 `days` 个交易日（`window.days`=请求值 / `observed_days`=实际跨度 / `samples`=完整日数，三者并排使天数不符不可能悄悄发生）；连续上榜天数（按当日 `main_net_inflow` Top-N，`top_n` 默认 20、tiebreak `board_code ASC`）、连续净流入/流出天数、龙头更替次数、板块涨停家数序列；**完整日闸门** = 只统计当日有 `capture_kind='eod_full'` 行的日子（`poll`-only 日进 `missing_days`，**绝不**当 0 流入）；`available_from`（该维度最早完整日，可为 null）与 `attribution` 必填——`industry`/`region` = `current_sw_snapshot`（**按当前分类回溯，非当时成分**），`concept` = `point_in_time`（成分按 `concept_member_changes` 反推）；该维度一行都没有时早退（`observed_days=0`、`missing_days=[]`，不查行情表） | `/api/v1/market/sector-trends` |

## 个股

| 功能 | 说明 | 代码入口 |
|---|---|---|
| 公司分析覆盖池 | `/company` 标的覆盖池与买方排雷筛选工作台：申万一级筛选、红线预警/盈利质量/近90日解禁一键过滤、多标的横向对比 Comps（最多 8 家），行点击直达公司深度研判台 | `frontend/src/pages/company` · `frontend/src/features/company` · `/api/v1/companies` |
| 个股详情 | 公司深度研判台（1 总览「投行一页纸」+ 左侧 9 维尽调目录：基本信息/风险红线/财务/估值/商业模式/竞争力/管理层/股东股权/事件驱动）：EV/净负债带、红线雷达、行业工作台 KPI 穿透、杜邦拆解、盈利含金量（净现比/收现比/近似FCF）、单季/TTM/年度/累计多口径三表与修订追溯、足球场图、P25/P50/P75 估值通道、申万 L3 自动 Comps 表与 PB-ROE 散点、3×3 情景敏感性矩阵；保留既有日线 K 线、报价条、成长与盈利、股性事实行、公司概况、「记一笔」决策日志与五类事件联动 | `frontend/src/pages/stock-detail` · `frontend/src/features/stock-detail` · `frontend/src/features/company` · `/api/v1/companies` · `/api/v1/exchanges`（`/{exchange}/stocks/{symbol}/quotes`·`/financial-summary`·`/financial-statements`·`/valuation-history`）· `/api/v1/market`（`/dragon-tiger`·`/announcements` 等，均支持 `symbol`）· `/api/v1/journal` |
| 个股搜索 | 代码/名称/拼音搜索 | `frontend/src/features/search` · `/api/v1/exchanges` |
| 股票名录与分类 | 交易所名录、类别、enriched 列表（含行业与估值字段） | `/api/v1/exchanges` |
| 次新股 | 次新股列表与追踪 | `frontend/src/shared/api/market.ts` · `/api/v1/new-stocks` |

## 用户功能

| 功能 | 说明 | 代码入口 |
|---|---|---|
| 自选股 | 用户自选列表 + 标题/清空（数据归属按 `user_id` 隔离，需登录）；路由 `/watchlist`（**2026-11-18**：从 redirect 升回真页面，独立工作台：清单 + 体检入口 + 标签速览；顶栏★自选抽屉全局可达）、`/me?tab=watchlist`（保留同一面板）。**2026-10-19 修**：未登录（或登录态未确定）时加的自选会在登录后**自动合并到账户**；某只票行情取不到时**仍留行**（`行情未取到` + 可直接移除），不再静默丢行；行内移除按钮有可访问名称，今日体检卡片也提供「从自选移除」 | `frontend/src/features/watchlist`（`WatchlistPanel` / `WatchlistTable`） · `frontend/src/pages/watchlist` · `/api/v1/watchlists` |
| 决策日志与归因 | 用户 30 秒记录一次判断（thesis / invalidation / horizon 三必填），创建时自动落市场快照（价格、MA20 距离、情绪分位、板块状态、当日事件、估值位置）；到期自动算 outcome/bench/excess 与是否触及失效条件，用户从五类归因里选一个，长期统计「最常犯的错」。创建后不可改、一次只可复盘一次；`reviewed_n<5` 不显示占比。**入口直达**：体检卡片「记一笔」带入标的（`/me?tab=journal&symbol=&from=triage`）；`/me` 两个 Tab 带待办角标；产物在 reconcile 尾步**按天/按版本自愈**。路由 `/me?tab=journal` | `frontend/src/features/journal`（`JournalPanel` / `EntryForm` / `ReviewModal`） · `/api/v1/journal` |
| 风险管理工作台 | `/risk/**` 机构级风控工作台（风控驾驶舱/个股防线台账/组合暴露与压测/系统性风险预案/规则引擎与审计）：四级回撤滑行道、历史模拟 VaR/CVaR、三线合一止损标尺、事前开仓 What-If 试算、申万行业集中度与相关性矩阵、情景压力测试及 90 日违纪成本审计 | `frontend/src/pages/risk` · `frontend/src/features/risk` · `/api/v1/risk` |
| 自定义标签 | 标签分组总览与按标签看股票；路由 `/me?tab=tags`（`/tags` redirect 到此）、`/tags/:tagName`（**redirect** 到 `/me?tab=tags&name=`） | `frontend/src/features/watchlist`（`TagsOverview` / `TagsPanel`） · `/api/v1/tags` |
| 今日体检 | 自选的事实清单（10 个事实型探测器：跌破 20 日线 / 跌得急 / 放量异动 / 涨停与炸板 / 新公告 / 龙虎榜 / 创 60 日新高新低 / 所属板块在动 / 30 天内解禁 / **监管异动（价格 3 日偏离 + 换手率旁路）**），分级只有 风险 / 事件 / 关注 / 背景；`as_of` = 最近完整交易日；缺数据的检查逐项留痕（`unavailable` 是**人话** label，机器 key 只在 `unavailable_keys`，不上屏）；四态显式（`state`：有命中 / 全静默 / 无数据日 / 无自选），无自选给「添加自选」入口；路由 `/me?tab=triage`（**默认 Tab**；独立 `/today` 推迟，见 S8.1） | `frontend/src/features/triage`（`TriagePanel`） · `/api/v1/watchlists/triage` · `backend/app/services/triage_detectors.py`（10 探测器） / `triage_service.py`（装载+组合） |
| 账号设置 | 已登录用户自助修改自己的用户名 / 邮箱 / 显示名（唯一性校验 + 审计） | `frontend/src/features/auth/components/ProfileModal.tsx` · `PATCH /auth/profile` |
| 登录 / 会话 / 改密 | 独立认证库、HttpOnly Cookie、CSRF 双防御；**邀请制**（自助注册已关闭，[ADR 0015](./decisions/0015-invite-only-provisioning-and-admin-console.md)） | `frontend/src/pages/login` · `frontend/src/pages/change-password` · `frontend/src/features/auth` · auth-service `/auth` · gateway `forward-auth` |
| 用户管理（admin） | 开户（角色必选）· 停用/启用 · 角色替换 · 重置密码 · 审计检索；一次性临时密码 + 强制首登改密 | `frontend/src/pages/admin-users` · `frontend/src/features/admin` · auth-service `/auth/admin/*`（需 `users:manage`） |

## 行业投研

> **本板块需 `research:read` 权限才可读**（[ADR 0008](./decisions/0008-research-read-requires-permission.md)，仅 researcher / analyst / admin）：
> `/industry*` 路由（由 `/research*` redirect 而来，redirect 不放宽权限）、`/api/v1/industries*` 与
> **统一指标读面 `/api/v1/metrics*`**（router 级依赖，[backend/app/api/v1/metrics.py](../backend/app/api/v1/metrics.py)）同样受限（匿名 401、无权限 403）；
> 公开行情（行情台首页 / 个股 / 指数）不受影响。

| 功能 | 说明 | 代码入口 |
|---|---|---|
| 行业列表 | 已产品化行业（当前：生猪养殖"猪智投"）；路由前缀迁移到 `/industry`（由 `/research` redirect） | `frontend/src/pages/industry` · `/api/v1/industries` |
| 投研工作台 | 四 Tab：投资看板 / 行业知识库 / 行情调研追踪 / 交易管理（路由 `/industry/:industryKey`，由 `/research/:industryKey` redirect） | `frontend/src/pages/industry/workbench` · `frontend/src/features/industry-research` · `/api/v1/industries` |
| 指标注册表 | `metric_key → {名称,单位,频率,源优先级,层级,参考区间,口径版本}` 由后端下发驱动前端渲染；未登记 `metric_key` 一律拒绝（404） | `backend/app/services/`（industry registry）· `/api/v1/industries` · `/api/v1/metrics` |
| 统一指标读面 | 行业/情绪/宏观/策略因子共用 `industry_metrics` 单表，`scope_key`（DB 列名仍为 `industry_key`）区分 scope；每指标最新值 + 窗口内序列，均带 `source / as_of / freq / caliber_version` 四徽章，其中 `as_of_source` 标注 PIT 实际可得日是否回退（`published_at` \| `period`）；**缺数可见**：`value=null` 的点另带 `missing_reason`（缺数原因码）与 `coverage`（该行覆盖率，取 `extra` 里 `coverage`/`weight_coverage`/`member_coverage` 之首），前端据此区分「源侧滞后」与「真缺数」（Ruling 61） | `/api/v1/metrics/latest` · `/api/v1/metrics/series` · `frontend/src/features/industry-research/components/MetricBadge.tsx` |
| 规则引擎与信号 | 周期阶段判定、参考区间随政策生效日切换、信号可回测可审计 | `/api/v1/industries` · `backend/tests/benchmarks/test_rule_engine_bench.py` |
| 策略引擎 | 机构级投研策略工作台（路由 `/strategy`）：3 套内置模板（GARP 质量成长 / 周期景气反转 / A股情绪冰点均值回归）+ 用户自定义策略 CRUD（`user_strategies`）；实时 5 段选股漏斗（排雷/流动性/因子/上限）、五态市场状态仓位闸门、4 种配权模式、PIT 证据链滑出抽屉（直连自选与决策日志「记一笔」）、以及 IS/OOS 组合回测与月度收益/参数高原/行业相关性/PIT 审计诊断 | `frontend/src/pages/strategy` · `frontend/src/features/strategy` · `/api/v1/strategies` · `backend/app/services/strategy_engine.py` · `backend/app/services/strategy_service.py` |

## 数据管道与运维

| 功能 | 说明 | 代码入口 |
|---|---|---|
| 异步任务与手动回补 | 队列触发抓取/计算，任务状态可查 | `/api/v1/tasks` |
| 定时采集 | APScheduler 增量 + 对账式自愈（宿主睡眠/容器重启后自动收敛） | `backend/app/scheduler/` |
| 采集 Worker | RabbitMQ 消费者，与定时任务共用同一 ingest 方法 | `backend/app/workers/` · `backend/app/core/mq.py` |
| 原始响应备份 | 每次上游调用以 JSONL 原子写入 `data/`（对账兜底依据） | `backend/app/services/data_saver.py` |
| 数据质量台账与隔离 | 每次采集落 `ingest_batches` 终态（accepted/partial/quarantined/replayed/failed）；校验拒绝的行进 `ingest_quarantine`（带 `reason_code`，不再静默 skip）；11 条声明式期望（行数/非空率/OHLC/价格恒等式/broken_rate 区间/限售覆盖制/申万一级 31 等）在对账尾巴执行并落 `data_quality_runs`；`/ops/data-quality` 读时计算返回 pass/warn/fail/error 与阻断标记 | `/api/v1/ops/data-quality` · `backend/app/services/ingest_pipeline.py` · `backend/app/services/data_expectations.py` · `backend/app/models/data_quality.py` |
| 内容事实层（公告切片） | 四表 + 一条只读视图：`content_items`（**唯一写入口/唯一真相**：`content_type`/`source_name`/`publisher_tier`/`title`/`published_at`/`url`/`raw_hash`/`extracted`，无用户状态列、无正文列，幂等键 `uq_content_items_source_hash`）· `content_entities`（`(content_id, entity_type, entity_id)` 复合主键，公告自带 `sec_code` 优先于标题解析）· `content_metrics`（定期报告 `revenue`/`net_profit`，PIT `f_ann_date <= published_at`，`source_span.kind='structured'`）· `user_content_state`（按 `(user_id, content_id)` 的已读/处理状态，**不进事实层**）；旧表 `announcements` 已由迁移 `c1d2e3f4a5b6` 替换为**同名只读视图**（回填存量后 `DROP TABLE`），`INSERT` 被 PG 直接拒绝，仓库层只剩 `list_announcements` 读视图 | `backend/app/models/content.py` · `backend/app/repositories/content_repo.py` · `backend/app/services/announcement_service.py` |
| 存储健康 | 表大小/死元组/最近 vacuum/`daily_quotes` 分区状态/未来分区覆盖；`scripts/db_health.sh` 为同口径命令行版；保留策略周六清理账本与盘中 poll（90/180/365 天）；财务原始响应按 365 天归档到 gzip JSONL | `/api/v1/ops/db-health` · `backend/scripts/partition_daily_quotes.py` · `backend/scripts/archive_financial_raw.py` · `scripts/db_health.sh` |
| 单规则事件研究回测 | 按 `rule_key`（信号类型）+ 窗口跑历史事件研究：资产 = 信号日 SCD2 成分股等权中位数，基准 = 指数同窗口收益；`split` 必填（样本内/样本外），PIT 未通过或窗口内无信号直接 422 拒绝落库；统计（n/均值/中位数/胜率/超额）逐期限落 `backtest_runs`，n<30 显式标记 `insufficient_sample`（不粉饰） | `/api/v1/backtests` · `backend/app/services/backtest_service.py` · `backend/app/models/research_backtest.py` |
| PIT 读面 | `/metrics/latest` 与 `/metrics/series` 支持 `as_of`：只返回该日之前已发布（`published_at`）的值；缓存键含截止日，历史视角不会被最新修订污染。回测侧拒绝生成时间晚于生效日的信号 | `/api/v1/metrics/latest?as_of=` · `/api/v1/metrics/series?as_of=` · `backend/app/repositories/industry_metric_repo.py` |
| 财报重述留痕 | 主表修订覆盖前，旧值快照进 `financial_report_revisions`（公告日/修订标记/口径/`as_of`）；`GET .../financial-reports/{end_date}/revisions` 按替代时间倒序返回，回答"当时看到的数是什么" | `/api/v1/exchanges/{exchange}/stocks/{symbol}/financial-reports/{end_date}/revisions` · `backend/app/models/financial.py` |
| 跨源校验 | 抽样 12 只（`md5(symbol)` 定序，可复现）用**无血缘**的东财 push2his 比对当日收盘价（容差 0.5%）与涨跌幅（0.3pp）；一致率 ≥95% pass / ≥85% warn / 否则 fail；**源不可用是 error 不是 pass**，绝不自动改数据。每周六 04:30 执行并落 `data_quality_runs`，`/ops/verification` 只读取最近结果 | `/api/v1/ops/verification` · `backend/app/services/verification_service.py` |
| 指标溯源 | 6 个跨页共用指标（涨停家数/炸板率/1进2/成交额/上涨家数/申万一级涨跌幅）的"显示值 → 口径版本 → 来源表行数 → 批次 → 原始 JSONL → 质量/新鲜度"链路；前端 `ProvenanceLink`/`DataPoint` 按需打开抽屉（不占首屏）；`/ops/consistency` 用两条独立路径对同一事实做交叉校验 | `/api/v1/provenance` · `/api/v1/ops/consistency` · `backend/app/services/lineage_registry.py` · `backend/app/services/provenance_service.py` · `frontend/src/features/provenance` |
| 聚类分析 | 股票行为相似性聚类与解释（**前端无入口，API 保留**） | `/api/v1/clusters` |

## 维护说明

- 新增功能：在本表加一行 + 在 `frontend/src/app/router/index.tsx` 挂路由（若有页面）
- 下线功能：删代码**同时**删除本表对应行，否则文档门禁失败
- 本表与路由/接口不一致时，以代码为准并当轮修正本表
