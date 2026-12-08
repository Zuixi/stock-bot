status:      completed
scope:       /market 模块左树（IA §5.1 第三层）+ 板块中心升格 + 概念详情趋势卡 + 自选两级 surface（顶栏★抽屉与 /watchlist 独立页）；零后端
touches:     frontend/src/app, frontend/src/pages/watchlist, frontend/src/pages/market-hot-sectors, frontend/src/pages/market-concept, frontend/src/features, frontend/scripts/check-routes.mjs, docs/design/ia-*.md, docs/architecture/frontend/ARCHITECTURE.md, docs/features.md
updated:     2026-11-18
next-action: -
---

# 市场模块树与自选两级 surface — 实施计划

设计文档（唯一依据）：[docs/design/market-module-tree-and-watchlist-page.md](../docs/design/market-module-tree-and-watchlist-page.md)。执行模式：supervising-pi-worker——主代理铺共享契约并验收，pi worker 按任务规格独立开发。

## Task 0（基线，主代理自己做——共享契约，并行任务的公共依赖）

- `frontend/src/app/router/route-manifest.ts`：删 `legacy-watchlist` redirect；加 `watchlist` page 条目（`requiresAuth`）；导出 `MARKET_MODULE_TREE`；头部路由计数注释同步（15/8 → 14/7）。
- `frontend/src/app/router/route-elements.tsx`：注册 `WatchlistPage`。
- `frontend/src/pages/watchlist/index.tsx`（新）：`WatchlistPanel` + 体检入口卡 + `TagsOverview`。
- 自检：`cd frontend && npx tsc --noEmit`。
  （此刻 `check:routes` 预期红——契约侧归 T-D，应用补丁后转绿。）

## Task A（pi）：MainLayout 挂树 + 顶栏★自选抽屉 + UserMenu「我的工作台」

Scope（仅此 3 文件）：`frontend/src/app/layouts/MainLayout.tsx`、`frontend/src/features/auth/components/UserMenu.tsx`（修改）、`frontend/src/features/watchlist/components/WatchlistDrawer.tsx`（新建）。验收：`npx tsc --noEmit`。

## Task C（pi）：板块中心文案 + 概念详情「板块趋势」卡

Scope（2 新 2 改）：`frontend/src/shared/api/sectorTrends.ts`（新）、`frontend/src/features/market/components/BoardTrendCard.tsx`（新）、`frontend/src/pages/market-hot-sectors/index.tsx`、`frontend/src/pages/market-concept/index.tsx`。验收：`npx tsc --noEmit`。

## Task D（pi）：门禁契约同步（redirect 8→7）

Scope：`frontend/scripts/check-routes.mjs`、`docs/design/ia-investment-research-platform.md`、`docs/architecture/frontend/ARCHITECTURE.md`、`docs/features.md`。验收：`node scripts/check-routes.mjs`（worktree 内即绿，基线已含 Task 0 的路由声明）。

## 验收协议（主代理）

1. 三份 `<task>.exit` 全 0；`<task>.files` 与 Scope 逐一比对，无越界、无碰撞；
2. 补丁应用回主仓后**自跑**：`npx tsc --noEmit`、`npm run check:routes`、`npm run build`、`bash scripts/doc_gate.sh`、`bash scripts/slop_scan.sh`；
3. 浏览器实测四个面：左树（/market 有、/company 无）、抽屉（开合/列表/入口）、`/watchlist` 页、概念榜/趋势卡；
4. e2e：若 fixtures 支持 API mock 则本地跑新增用例，否则 tsc+浏览器验证并注明 CI 路径；
5. Changelog 补记 + `bash scripts/self_review.sh`；孤儿进程清扫。

## 决策日志

- 2026-11-18：owner 拍板方案 A/左树/两级自选（见设计文档 §2）；排行叶子 key 取 `RANKING_BOARD_TABS[0].key`（`market_cap`），manifest 保持零依赖、字面量+注释锚定。
