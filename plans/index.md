# plans 索引

状态视图。**新增计划必须在此登记**；`status` 只允许来自可核对的事实，不作推断。

- `completed` — 正文声明已完成，或代码/部署现状可核对
- `active` — 正文声明仍有未完成阶段
- `unverified` — 无状态声明且无可靠佐证；回访该计划时补认
- `superseded` — 被后续计划取代

| 文件 | 日期 | 主题 | 状态 | 依据 |
|---|---|---|---|---|
| [industry-research-workbench.md](./industry-research-workbench.md) | (未注明) | 行业投研工作台（猪智投）产品化主线 | active | `AGENTS.md` 列为本项目产品化方向 |
| [2026-09-02-industry-workbench-hardening.md](./2026-09-02-industry-workbench-hardening.md) | 2026-09-02 | 工作台加固（P1–P4 评审修复） | unverified | 复选框 0✓/43☐ |
| [2026-09-03-akshare-integration.md](./2026-09-03-akshare-integration.md) | 2026-09-03 | AKShare 真实数据接入 + Playwright 浏览器验证 | unverified | 与 [ADR 0001](../docs/decisions/0001-single-primary-source-tushare.md) 相关：其兜底路径后续实测容器内不可用 |
| [2026-09-03-kline-component-upgrade.md](./2026-09-03-kline-component-upgrade.md) | 2026-09-03 | K 线组件升级 | unverified | 复选框 47✓/0☐ |
| [2026-09-03-kline-p4-ui-iteration.md](./2026-09-03-kline-p4-ui-iteration.md) | 2026-09-03 | K 线 P4 UI 迭代 | unverified | 复选框 16✓/0☐ |
| [2026-09-03-market-data-face.md](./2026-09-03-market-data-face.md) | 2026-09-03 | 市场数据面 | unverified | 复选框 0✓/84☐ |
| [2026-09-03-unit-normalization.md](./2026-09-03-unit-normalization.md) | 2026-09-03 | 单位口径统一 | unverified | 复选框 0✓/7☐；`tests/benchmarks/test_normalization_bench.py` 存在 |
| [2026-09-03-workbench-p3-p6-completion.md](./2026-09-03-workbench-p3-p6-completion.md) | 2026-09-03 | 工作台收尾（P3 剩余 + P5 + P6） | completed | 正文声明：五阶段全部落地并提交 |
| [2026-09-09-auth-gateway-implementation.md](./2026-09-09-auth-gateway-implementation.md) | 2026-09-09 | 认证微服务 + API Gateway + 多用户数据归属 | completed | `docker-compose.yml` 已含 `gateway`/`auth-service`/`forward-auth`/`migrate-auth` |
| [2026-09-09-benchmark-tiers.md](./2026-09-09-benchmark-tiers.md) | 2026-09-09 | Benchmark 分级（Tier 1/2）与门禁 | unverified | `scripts/bench.sh` + `benchmarks/baseline.json` + `tests/benchmarks/` 齐全 |
| [2026-09-11-public-market-homepage.md](./2026-09-11-public-market-homepage.md) | 2026-09-11 | 公开行情台首页（定位拍板） | unverified | 正文为定位拍板；`frontend/src/pages/market*` 已存在 |
| [2026-09-11-public-market-homepage-tasks.md](./2026-09-11-public-market-homepage-tasks.md) | 2026-09-11 | 公开行情台首页（Phase 0–3 任务分解） | unverified | 复选框 0✓/90☐ |
| [2026-09-14-limit-up-sentiment.md](./2026-09-14-limit-up-sentiment.md) | 2026-09-14 | 连板梯队与市场情绪 | unverified | 复选框 0✓/60☐ |
| [2026-09-17-data-sync-self-healing.md](./2026-09-17-data-sync-self-healing.md) | 2026-09-17 | 对账式自愈数据面 | active | 正文声明：Phase 1+2 已实机验收，Phase 3 待排期 |
| [2026-09-17-market-sentiment-overhaul.md](./2026-09-17-market-sentiment-overhaul.md) | 2026-09-17 | 市场数据可信度与实时化改造 | completed | 正文声明：Phase 0–3 全部实施完毕并通过门禁 |
| [2026-09-18-concept-boards-and-new-stocks.md](./2026-09-18-concept-boards-and-new-stocks.md) | 2026-09-18 | 概念板块成分 + 次新股追踪 | completed | 正文声明：T0–T16 全部落地（T17 刻意跳过） |
| [2026-09-23-documentation-system.md](./2026-09-23-documentation-system.md) | 2026-09-23 | 文档系统建设（分层知识库 · 决策记录 · 操作层） | completed | 正文头部与 §十 实施记录；偏离项已逐条说明 |
| [2026-09-24-docs-system-phase2.md](./2026-09-24-docs-system-phase2.md) | 2026-09-24 | 文档系统二期（权威矩阵 · CI doc_gate · first-run · slop_scan） | completed | 正文 status: completed；Changelog 2026-09-24 |
| [2026-09-29-xuantian-capacity-ingest-gating.md](./2026-09-29-xuantian-capacity-ingest-gating.md) | 2026-09-29 | 玄田产能数据直连 + ingest 三层增量门控 | active | 7 Task 全部完成+final review 修正 |
| [2026-10-12-market-hotspot-persistence-and-trends.md](./2026-10-12-market-hotspot-persistence-and-trends.md) | 2026-10-12 | 市场热点数据持久化与趋势追踪（个股级涨停事实 · 东财实时源日终捕获 · 覆盖率对账 · 趋势/分位端点） | completed | 8 Task 全部落地（T1–T8 提交见正文「实施结果」）；门禁 **811 passed / 67 deselected / 0 failed**；最终评审见 `docs/Changelog.md` |
| [2026-10-12-investment-research-platform-ia.md](./2026-10-12-investment-research-platform-ia.md) | 2026-10-12 | 投研工作台信息架构与数据模型主线（10 导航 · 6 地基 · 原料视图分离 · 8 Wave 倒序路线图 · 58 spec 拆分） | active | 头部 `status: active`；契约在 [docs/specs/](../docs/specs/README.md)；进度见正文 §13（Wave 0 关门 + Wave 1 进行中）。**2026-10-16 owner 裁定偏离**：S2.5 用户研究假设先于 S1.7–S1.14 交付（研究过程无处沉淀是投研缺口的实测根因）|
| [2026-10-18-sentiment-metric-tracking.md](./2026-10-18-sentiment-metric-tracking.md) | 2026-10-18 | 短线情绪指标持久化与历史追踪（温度计 9 张卡可点 · 单指标详情页 · 情绪脉搏/阶段 · 小样本治理） | completed | 头部 `status: completed`；5 个 Task 全部勾选；真库实测回填 244 行、`2026-10-16` 与快照逐字一致；后端相关 54 passed / ruff / mypy / 前端 tsc / build / check:routes 通过；全量 1862 passed（1 条并行 DB flake） |
| [2026-10-18-decision-journal.md](./2026-10-18-decision-journal.md) | 2026-10-18 | 决策日志与归因（P1）：3 行必填 + 自动快照 + 到期结果 + 五类归因 + 个人「最常犯的错」统计；2 张表、0 新 cron | active | 头部 `status: active`；契约 [S9](../docs/specs/S9-decision-journal.md) |
| [2026-10-17-watchlist-triage-impl.md](./2026-10-17-watchlist-triage-impl.md) | 2026-10-17 | 自选体检的**实现计划**（任务 1–8：探测器 / 上下文装载 / API / 反 N+1 测试 / 前端 Tab / 合规脚本 / 文档 / 集成证明）| active | 头部 `status: active`；执行用 subagent-driven-development |
| [2026-10-17-watchlist-triage.md](./2026-10-17-watchlist-triage.md) | 2026-10-17 | 散户工具型「自选体检」（只看自选 · 8 个事实型探测器 · 零新表读时算 · 噪声控制当门禁）；**放弃预测型信号清单**（标定证伪）；不做社区/跟单，不动 `/market` 与 6 个一级导航 | draft | 头部 `status: draft`；契约在 [docs/specs/S8](../docs/specs/S8-watchlist-triage.md)；标定证据在 [signal-rule-calibration](../docs/design/signal-rule-calibration.md) |
| [2026-10-13-frontend-design-remediation.md](./2026-10-13-frontend-design-remediation.md) | 2026-10-13 | 前端设计整改（导航形态与三层布局 · 信息去重 · 字体与量级色阶 token · 对比度 AA · 四档响应式断点 · 文案与品牌） | **completed** | §0 五项裁定已完成（A1 / B2 / C1→实际 C2 / D1 / market-data-sources）；Phase 0–4 全部完成，**Phase 0 冻结的五条红线（0.2–0.6）全部转绿**且无回归。B2 使 Phase 3 成本约 B1 的三倍（逐组件窄屏形态），D1 使 landing 只做压缩排序、不删不迁 |
| [2026-10-14-invite-only-provisioning-and-admin-console.md](./2026-10-14-invite-only-provisioning-and-admin-console.md) | 2026-10-14 | 邀请制开户与管理员控制台（关闭自助注册 · 管理员预开户 + 临时密码强制改密 · `/auth/admin/*` 用户 CRUD 与角色分配 · 首个 admin 引导 CLI） | completed | 头部 `status: completed`；Phase 0–7 全部落地：auth 89 + forward-auth 14 测试绿，容器实测 bootstrap→开户→强制改密→/api 恢复全链路通过，Playwright 93 passed |
| [2026-10-16-derived-metrics-converge.md](./2026-10-16-derived-metrics-converge.md) | 2026-10-16 | 派生指标日更收敛（§S1.7–§S1.13 追上 T-1 + 薄日不发布值） | completed | 头部 `status: completed`；9 步全勾选；真实栈实测：hero `as_of=2026-10-15`/`stale=false`，10/12 薄行由 3 条腿改写为 11 条腿，库内行数 4002→4005，再跑一轮三腿零外呼 |
| [2026-10-19-market-panorama.md](./2026-10-19-market-panorama.md) | 2026-10-19 | A股全景市场结构脉搏（三张日表 + `/market/panorama` + 罗盘/KPI + 卡片变化层） | completed | 244 天回补；冷请求 19–31ms；e2e 相关 48 passed、全量 253 passed / 13 skipped；未做跨卡筛选/热门板块新进/热力图 5D-20D |
| [2026-10-19-stock-detail-overhaul.md](./2026-10-19-stock-detail-overhaul.md) | 2026-10-19 | 标的详情页整改（**P0/P1/P2 全部落地**：5 处「页面说假话」· K 线跨 pane 联动/数据条/事件标记 · 报价条 52 周与分位 · 分块边界 · 记一笔/股性/公司概况 · 两条新机械门禁） | completed | 头部 `status: completed`；§10 实施结果：`self_review --full` 全绿（mypy 220 文件 / **pytest 1818 passed** / doc_gate 16 / check:routes 89 / check:api-fields 37 / check:chart-theme 4）、build ✓、详情页 e2e **107 passed / 1 skipped**、邻域回归 **84 passed**；错所探活 2→0、布局位移 0px 实测 |
| [2026-11-11-reliability-and-research-quality.md](./2026-11-11-reliability-and-research-quality.md) | 2026-11-11 | Phase 2：可靠性闭环（重试队列/全域名自愈/A 类当日必达）+ 研究质量（PIT/回测/证据链/溯源全覆盖）；把 SLO 与投研可信度做成机械门禁 | active | 头部 `status: active`；Sprint 1–4 待执行，先 R1 重试队列 |
| [2026-11-11-data-platform-hardening-p5-p7.md](./2026-11-11-data-platform-hardening-p5-p7.md) | 2026-11-11 | P5–P7 数据平台加固（清洗分层 staging/quarantine/期望 · 存储分区与膨胀治理/恢复演练 · 数字级溯源与跨页一致性；把"一流"落成 8 条可机械验收判据） | active | 头部声明；**代码/迁移/端点/前端/门禁已完成**（§11 实施结果）；开发栈已执行分区切换（44 分区）、VACUUM FULL 与恢复演练（RTO 126s） |
| [2026-11-11-wave2-content-foundation.md](./2026-11-11-wave2-content-foundation.md) | 2026-11-11 | Wave 2 Plan 1：内容事实层 + 公告切片（S3.1 四表 · cninfo 公告迁移 · 定期报告财务结构化 join · `/news` 公告 Tab；只存链接、不上 LLM） | active | 头部 `status: active`；契约 [S3-content.md](../docs/specs/S3-content.md)（含 2026-11-11 三处 owner 裁定） |
| [2026-11-11-wave2-research-reports.md](./2026-11-11-wave2-research-reports.md) | 2026-11-11 | Wave 2 Plan 2：券商研报结构化切片（东财元数据 · 评级/EPS/PE/目标价 · 有效研报三条判据 · `/news` 研报 Tab；`core_view` 明确未抽取） | completed | 头部 `status: completed`；client/ingest/API/调度/回补/前端/e2e 全落地，复用 Plan 1 四表不新建迁移 |
| [2026-10-16-t0-after-close-expected-latest.md](./2026-10-16-t0-after-close-expected-latest.md) | 2026-10-16 | 当日盘后（T+0）纳入期望集 + 新鲜度去自指（落实 `data-sync-self-healing` 的"另立任务"） | completed | 头部 `status: completed`；P0.5–P10 全部落地（ADR 0020）。**真库实证**：周六启动对账 `expected_latest=2026-10-16`（此前当日 0 行 → 5567 行）、收敛 `target=2026-10-16`、hero `as_of=expected_as_of=2026-10-16`/`lag=0`/`stale=false`/`11-11 条成分`/`w=1.0`；`/market/data-freshness` 给出 `calendar_expected_latest=2026-10-16` 与 `expected_latest_source=gated`。门禁：ruff ✓ / mypy ✓ / **pytest 1489 passed**（4 个失败均来自并行工作流 `insider_net_change_daily` 未接腿，与本任务无关）/ tsc ✓ / doc_gate ✓ |
| [2026-11-18-market-module-tree-and-watchlist-page.md](./2026-11-18-market-module-tree-and-watchlist-page.md) | 2026-11-18 | 市场模块左树（IA §5.1 第三层）+ 板块中心升格 + 概念详情趋势卡 + 自选两级 surface（顶栏★抽屉 + /watchlist 独立页）；零后端 | completed | 头部 `status: completed`；验证：check:routes 89 PASS / tsc / build / doc_gate 13/13 / 新 e2e `marketSubnavWatchlist.spec.ts` 7 passed / 邻域回归 63 passed + userIsolation 2 passed / 浏览器实测（趋势卡真数据 BK1716、抽屉、守卫、高亮） |
| [lifecycle-architecture.md](./lifecycle-architecture.md) | (未注明) | 涨停/跌停生命周期作战台 P1–P5（封板质量 · episode 引擎 · 次日溢价分桶 · 自选盘中态 · 跌停事实表） | completed | 头部 2026-12 状态注记：P1–P5 全部落地；读面 `lifecycle_read_service.py`、页面 `pages/market/lifecycleSection.tsx`、e2e `lifecycle.spec.ts` 均在库；跌停回补需手工跑 `scripts/backfill_limit_down.py`（周期调度未注册，文中已注明） |
| [2026-12-08-market-macro-to-micro-ia.md](./2026-12-08-market-macro-to-micro-ia.md) | 2026-12-08 | `/market` 宏观到微观信息流重构（海外市场 → 大宗商品 → 外汇与美债 → A股 9 指数/热力图/涨跌分布/主力净流入/外资画像） | active | 头部 `status: active`；首版已落地（海外三组直出 + 大宗商品 33 品种 + 外汇/美债 5 指标 + A股 9 大指数/个股+板块热力图/陆股通持仓 API 与卡片）；待 Phase 3 评估北向沪/深股通分拆与活栈 E2E 联调 |

## 维护约定

- 状态变更只改本表与对应计划的头部，**不回改计划正文**
- `unverified` 的条目应随回访逐步收敛为 `completed`；长期无回访的计划保持 `unverified` 是可接受的（明确未知优于错误状态）
- 被取代的计划：状态改 `superseded`，并在"依据"列写替代计划文件名
