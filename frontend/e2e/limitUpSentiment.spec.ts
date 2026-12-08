import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

/**
 * 短线情绪 Tab E2E。契约（docs/design/limit-up-sentiment.md §5）：
 * - 本地自算路径下 封板时间 渲染 `--`（缺失 ≠ 0）
 * - 降级原因必须显示对应文案，不得显示"暂无数据"
 * - 三块各自降级：abort 一个端点，邻区仍正常
 * 2026-09-15 重设计：温度计根类 `.sentiment-header` → `.thermo`；
 * 比值字段（炸板率/晋级率）必须 ×100 渲染（后端 0.3421 → UI 34.21%）；
 * 环比 chip 与趋势线来自 `/sentiment/calendar`（无前值时只藏对应元素）。
 */
const LADDER = {
  as_of: "2026-09-08", as_of_prev: "2026-09-07", source: "local_calc",
  limits_present: true, is_partial: false, sw_coverage: 0.9333, degraded_reason: null,
  kpis: { zt_count: 75, dt_count: 1, zb_count: 39, broken_rate: 0.3421, yzt_avg_pct: 2.82,
          yzt_avg_open_premium: 1.1, yzt_n: 95, promo_1to2: 0.1585, promo_1to2_n: 82,
          promo_1to2_noisy: false, promo_2to3: 0.3077, promo_2to3_n: 13,
          promo_2to3_noisy: false, max_streak: 4 },
  echelons: [
    { streak: 4, label: "4连板", stocks: [
      { symbol: "600354", name: "敦煌种业", streak: 4, days_span: 4, boards_in_window: 4,
        missing_days: 0, sw_l1_name: "农林牧渔", sw_l3_name: "种植业",
        seal_time: null, seal_fund: null, break_count: null } ] },
    { streak: 1, label: "首板", stocks: [
      { symbol: "002274", name: "华昌化工", streak: 1, days_span: 5, boards_in_window: 5,
        missing_days: 5, sw_l1_name: "基础化工", sw_l3_name: "化学原料",
        seal_time: null, seal_fund: null, break_count: null } ] },
  ],
};

/** 两点历史：环比按设计文档 §5 取 `trade_date < as_of` 的最近一点（09-05），
 *  故 as_of 当日那点写实时 KPI 值（75）保持自洽，前一点给对比值（70）——
 *  不要把 as_of 当日那点当“前日”，它只喂趋势尾点。 */
const CALENDAR = [
  { trade_date: "2026-09-05", zt_count: 70, dt_count: 3, zb_count: 30, broken_rate: 0.3333,
    yzt_avg_pct: 1.8, promo_1to2: 0.2, promo_2to3: 0.4, max_streak: 5 },
  { trade_date: "2026-09-08", zt_count: 75, dt_count: 1, zb_count: 39, broken_rate: 0.3421,
    yzt_avg_pct: 2.82, promo_1to2: 0.1585, promo_2to3: 0.3077, max_streak: 4 },
];

function routeCalendar(page: import("@playwright/test").Page, json: unknown) {
  return page.route("**/market/sentiment/calendar*", (r) => r.fulfill({ json }));
}

test("情绪 Tab 展示梯队并遵守缺失值契约", async ({ page }) => {
  await page.route("**/market/limit-up-ladder*", (r) => r.fulfill({ json: LADDER }));
  await page.route("**/market/sector-limit-up*", (r) => r.fulfill({ json: {
    as_of: "2026-09-08", source: "local_calc", degraded_reason: null,
    unclassified_count: 2,
    items: [{ l3_code: "110703", l3_name: "生猪养殖", l1_code: "110000", l1_name: "农林牧渔",
              max_streak: 3, leader_symbol: "002714", leader_name: "牧原股份",
              leader_streak: 3, zt_count: 4 }] } }));
  await page.route("**/market/yesterday-limit-up*", (r) => r.fulfill({ json: {
    as_of: "2026-09-08", as_of_prev: "2026-09-07", source: "local_calc", degraded_reason: null,
    kpis: { n: 2, measured: 1, yzt_avg_pct: 10.0, yzt_avg_open_premium: 5.0 },
    items: [
      { symbol: "000001", name: "平安银行", prev_streak: 1, today_pct: 10.0,
        today_open_premium: 5.0, today_streak: 2, is_lu: true, touched: true, broken: false,
        suspended: false, missing_days: 0, sw_l3_name: "银行" },
      { symbol: "000002", name: "万科A", prev_streak: 1, today_pct: null,
        today_open_premium: null, today_streak: null, is_lu: false, touched: false,
        broken: false, suspended: true, missing_days: 1, sw_l3_name: "房地产" },
    ] } }));
  await routeCalendar(page, CALENDAR);

  await page.goto("/market");
  await page.getByRole("tab", { name: "短线情绪" }).click();

  // 梯队
  await expect(page.locator(".sentiment-ladder")).toContainText("4连板");
  await expect(page.locator(".sentiment-ladder")).toContainText("敦煌种业");
  // N天M板：boards_in_window(5) ≠ streak(1) → 必须渲染「5天5板」（窗口被截成两天时会变成 2 天以下）
  await expect(page.locator(".sentiment-ladder")).toContainText("5天5板");
  // 本地路径无封板时间 → `--`
  await expect(page.locator(".sentiment-ladder")).toContainText("--");
  // 停牌披露
  await expect(page.locator(".sentiment-ladder")).toContainText("缺少");
  // 温度计
  await expect(page.locator(".thermo")).toContainText("75");
  await expect(page.locator(".thermo")).toContainText("39");
  // 比值字段必须 ×100：broken_rate 0.3421 → 34.21%（历史 bug 是显示 0.34%）
  await expect(page.locator(".thermo")).toContainText("34.21%");
  // 晋级率同理：0.1585 → 15.85%
  await expect(page.locator(".thermo")).toContainText("15.85%");
  // 环比 chip：涨停 75 vs 前日 70 → +5；有前值时趋势线（svg）出现
  await expect(page.locator(".thermo").getByText("+5", { exact: true })).toBeVisible();
  await expect(page.locator(".thermo-trend__svg")).toBeVisible();
  // 申万 L3 热度榜：L1 过滤 tags 渲染、行列表含龙头；「仅看 ≥2 板」开关存在
  await expect(page.locator(".sector-limit-up")).toContainText("生猪养殖");
  await expect(page.locator(".sector-limit-up")).toContainText("牧原股份");
  await expect(page.locator(".sector-limit-up")).toContainText("仅看 ≥2 板");
  // 昨日涨停卡：卡头是表现日，卡内必须显式标注涨停日样本口径（防「数据落后」误读）
  await expect(page.getByText(/统计 9月7日 涨停股在 9月8日 的表现/)).toBeVisible();
  // 昨日表现：停牌票不得渲染 0.00%
  const suspendedRow = page.locator("tr", { hasText: "万科A" });
  await expect(suspendedRow).toContainText("停牌");
  await expect(suspendedRow).not.toContainText("0.00%");
});

test("限价缺失时显示原因而非空态", async ({ page }) => {
  await page.route("**/market/limit-up-ladder*", (r) => r.fulfill({ json: {
    ...LADDER, limits_present: false, degraded_reason: "price_limits_missing",
    kpis: null, echelons: [] } }));
  await page.route("**/market/sector-limit-up*", (r) => r.fulfill({ json: {
    as_of: null, source: "local_calc", degraded_reason: "price_limits_missing",
    unclassified_count: 0, items: [] } }));
  await page.route("**/market/yesterday-limit-up*", (r) => r.fulfill({ json: {
    as_of: null, as_of_prev: null, source: "local_calc",
    degraded_reason: "price_limits_missing", kpis: {}, items: [] } }));
  // 分区内**还有第五块**面板（次新股情绪，`/api/v1/new-stocks`）。不 mock 它 = 它打活栈；
  // 活栈无数据时它会渲染通用空态 → 下面的"本分区无「暂无数据」"断言**假红**
  // （实测：单跑绿、全量并发下红两次）。第四节面板全部给定降级原因，用例才真正确定性。
  await page.route("**/api/v1/new-stocks*", (r) => r.fulfill({ json: {
    as_of: null, degraded_reason: "price_limits_missing",
    unclassified_count: 0, items: [] } }));
  await routeCalendar(page, []);

  await page.goto("/market");
  await page.getByRole("tab", { name: "短线情绪" }).click();
  // **必须收进具体卡片**：给第五块面板也 mock 降级后，本分区里会有**两处**同款文案
  // （情绪温度计 + 次新股情绪）→ 裸 `getByText` 会 strict mode 崩（实测）。
  // 2026-11-12：温度计与脉搏合并成 hero 卡「情绪脉冲」，testid 随之改名（`section-<title>`）。
  await expect(
    page.getByTestId("section-情绪脉冲").getByText(/涨跌停价尚未回补/)
  ).toBeVisible();
  // P1-1 第二轮：本行**收进短线情绪分区**再数（断言没收窄语义，只是变精确）。
  // 页级 Tab 时代这里是全页 `getByText("暂无数据")` —— 当时除"指数总览"外只有本 Tab 的
  // 面板挂载在 DOM 里，全页 ≈ 本 Tab。第二轮改成**五个分区堆叠同屏**后，另外四个分区的
  // 空态（它们各自的端点在本用例里**没有** mock，打的是活栈）也会落进全页计数：
  // 实测在全量并发下命中过一次「别的分区空态」→ 假红（单跑 912ms 绿、全量红）。
  // 本用例要守的是「**本分区**用降级原因代替空态」，故作用域必须落在本分区；
  // 负向断言仍锚在上面那条正向断言（降级文案可见）之后，不是恒真。
  await expect(
    page.locator('[data-testid="market-section-sentiment"]').getByText("暂无数据"),
    "短线情绪分区在限价缺失时渲染了通用空态（应为降级原因）"
  ).toHaveCount(0);
});

test("单端点失败不牵连邻区", async ({ page }) => {
  await page.route("**/market/sector-limit-up*", (r) => r.abort());
  await page.route("**/market/limit-up-ladder*", (r) => r.fulfill({ json: LADDER }));
  await page.route("**/market/yesterday-limit-up*", (r) => r.fulfill({ json: {
    as_of: "2026-09-08", as_of_prev: "2026-09-07", source: "local_calc",
    degraded_reason: null, kpis: { n: 0, measured: 0 }, items: [] } }));
  await routeCalendar(page, CALENDAR);
  await page.goto("/market");
  await page.getByRole("tab", { name: "短线情绪" }).click();
  await expect(page.locator(".sentiment-ladder")).toContainText("敦煌种业");
  await expect(page.locator(".sector-limit-up")).toBeVisible();
});

// ───────────────────────────────────────────────────────────────────────────
// Task 13：盘中 / 收盘双口径切换 + 分时曲线。
// 契约：切换控件默认「收盘」（首屏行为不变）；切「盘中」后三张涨停卡带 mode=intraday
// 重取，卡头透传后端 as_of_label（"盘中 HH:MM" 或回落文案 "盘中不可用，已回落收盘"），
// 并在梯队处渲染盘中分时曲线（0/1 点退化为空态，不崩）。
// antd 5 Segmented 的 radio input 是零尺寸隐藏元素（Playwright 判 hidden），断言与点击
// 一律落在可见的 `.ant-segmented-item` 上、选中态以 `selected` 类为准（同 kline.spec.ts）。
// ───────────────────────────────────────────────────────────────────────────

/** 盘中口径的梯队友情 payload：as_of_label 必须原样透传，不得二次美化。 */
const INTRADAY_LADDER = {
  ...LADDER,
  source: "eastmoney_intraday",
  as_of_quality: "partial",
  as_of_prev: null,
  sw_coverage: null,
  as_of_label: "盘中 10:35",
};

const SECTOR_CLOSE = {
  as_of: "2026-09-08", source: "local_calc", degraded_reason: null,
  unclassified_count: 2,
  items: [{ l3_code: "110703", l3_name: "生猪养殖", l1_code: "110000", l1_name: "农林牧渔",
            max_streak: 3, leader_symbol: "002714", leader_name: "牧原股份",
            leader_streak: 3, zt_count: 4 }],
};

/**
 * 盘中口径板块 payload：**真实后端契约的字节级复刻** ——
 * 东财涨停池不映射申万，`l3_code/l3_name/l1_code/l1_name` 全为 null，板块名只在 `board_name`。
 *
 * 2026-09-21 线上故障的根源就是这个契约没被任何用例覆盖：组件里 `a.l3Code.localeCompare(...)`
 * 遇 null 抛 TypeError，而渲染异常边界只有全局那一层，于是整个短线情绪 tab 变成「页面渲染出错」。
 * 以后**盘中用例一律用这个 payload**，收盘用 SECTOR_CLOSE，两者不得互借。
 */
const SECTOR_INTRADAY = {
  as_of: "2026-09-08", source: "eastmoney_intraday", degraded_reason: null,
  unclassified_count: 0, as_of_label: "盘中 10:35",
  // ⚠️ 前两条 **故意在 (max_streak, zt_count) 上完全并列**：排序比较器是
  // `streak → count → 名称`，只有走到最后一个子句才会读 l3Code/boardName。
  // 若两条数据在数值上就分出胜负，null 分支永远不被执行 —— 测试会在缺陷存在时依然全绿
  // （本次就踩过：夹具 5板/2家 vs 2板/3家，加缺陷也测不出来；改成 5/2 与 5/2 后立即变红）。
  items: [
    { l3_code: null, l3_name: null, l1_code: null, l1_name: null, board_name: "家居用品",
      max_streak: 5, leader_symbol: "603816", leader_name: "顾家家居", leader_streak: 5, zt_count: 2 },
    { l3_code: null, l3_name: null, l1_code: null, l1_name: null, board_name: "医疗服务",
      max_streak: 5, leader_symbol: "300347", leader_name: "泰格医药", leader_streak: 5, zt_count: 2 },
  ],
};

const YESTERDAY_CLOSE = {
  as_of: "2026-09-08", as_of_prev: "2026-09-07", source: "local_calc", degraded_reason: null,
  kpis: { n: 0, measured: 0 }, items: [],
};

/** 两个升序分时点（>=2 点才画线）。 */
const INTRADAY_POINTS = [
  { id: 1, trade_date: "2026-09-08", captured_at: "2026-09-08T02:35:00+00:00",
    zt_count: 42, dt_count: 1, zb_count: 8, max_streak: 3 },
  { id: 2, trade_date: "2026-09-08", captured_at: "2026-09-08T02:40:00+00:00",
    zt_count: 55, dt_count: 0, zb_count: 11, max_streak: 4 },
];

/** 情绪 Tab 三个涨停端点按 URL 的 `mode` 分流（缺省=收盘），外加分时端点。 */
async function routeSentiment(
  page: import("@playwright/test").Page,
  { ladderIntraday = INTRADAY_LADDER, points = INTRADAY_POINTS } = {},
) {
  await page.route("**/market/limit-up-ladder*", (r) => {
    const mode = new URL(r.request().url()).searchParams.get("mode");
    return r.fulfill({ json: mode === "intraday" ? ladderIntraday : LADDER });
  });
  await page.route("**/market/sector-limit-up*", (r) => {
    const mode = new URL(r.request().url()).searchParams.get("mode");
    // 按 mode 给**真实契约**：盘中=SW 全 null + board_name；收盘=SW 有值。
    // （旧版这里恒返回 SECTOR_CLOSE，导致盘中用例实际拿的是收盘数据 → 掩盖了 null 崩溃）
    return r.fulfill({ json: mode === "intraday" ? SECTOR_INTRADAY : SECTOR_CLOSE });
  });
  await page.route("**/market/yesterday-limit-up*", (r) => r.fulfill({ json: YESTERDAY_CLOSE }));
  await page.route("**/market/sentiment/intraday*", (r) => r.fulfill({ json: points }));
  await routeCalendar(page, CALENDAR);
}

test("盘中/收盘切换默认收盘，切盘中后显示盘中口径与分时曲线", async ({ page }) => {
  await routeSentiment(page);
  await page.goto("/market");
  await page.getByRole("tab", { name: "短线情绪" }).click();

  const modeSwitch = page.locator('[data-testid="sentiment-mode-switch"]');
  const segItem = (text: string) => modeSwitch.locator(".ant-segmented-item").filter({ hasText: text });

  // (a) 切换控件存在
  await expect(segItem("盘中")).toBeVisible();
  await expect(segItem("收盘")).toBeVisible();
  // (d) 默认 = 收盘（首屏行为不变），且此时不渲染盘中口径标签
  await expect(segItem("收盘")).toHaveClass(/ant-segmented-item-selected/);
  await expect(segItem("盘中")).not.toHaveClass(/ant-segmented-item-selected/);
  await expect(page.locator(".section-card__asof-label")).toHaveCount(0);

  // 切到盘中
  await segItem("盘中").click();
  // (b) 卡头透传 as_of_label（"盘中 HH:MM"）
  await expect(page.locator(".section-card__asof-label")).toContainText(/盘中 \d\d:\d\d/);
  // (c) 分时曲线 svg 出现
  await expect(page.locator('[data-testid="sentiment-intraday-chart"] svg')).toBeVisible();
});

test("盘中口径板块卡按东财口径渲染且不崩（SW 字段为 null 的真实契约）", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (e) => pageErrors.push(String(e)));
  await routeSentiment(page);
  await page.goto("/market");
  await page.getByRole("tab", { name: "短线情绪" }).click();

  // 收盘口径：标题与列名都是申万语义
  await expect(page.getByText("申万三级最高板", { exact: true })).toBeVisible();
  await expect(page.locator(".sw3-head")).toContainText("细分行业");
  await expect(page.locator(".sw3-row__l3").first()).toHaveText("生猪养殖");

  // 切盘中：SW 字段全 null 的契约下也必须正常渲染
  await page
    .locator('[data-testid="sentiment-mode-switch"]')
    .locator(".ant-segmented-item")
    .filter({ hasText: "盘中" })
    .click();

  // (a) 绝不出现渲染错误（故障复现断言：旧代码此处会抛 null.localeCompare 并被兜底成错误页）
  await expect(page.getByText(/页面渲染出错|渲染失败/)).toHaveCount(0);
  expect(pageErrors).toEqual([]);
  // (b) 标题与列名切成东财口径
  await expect(page.getByText("盘中板块（涨停池口径）", { exact: true })).toBeVisible();
  await expect(page.locator(".sw3-head")).toContainText("板块名");
  // (c) 板块名来自 board_name（不是 "" 或 "--"）；两条并列项都必须渲染
  // 顺序不写死（浏览器本地化排序会变），但两条都必须在 —— 夹具并列就是为了强制走到名称比较子句
  expect(await page.locator(".sw3-row__l3").allInnerTexts()).toEqual(
    expect.arrayContaining(["家居用品", "医疗服务"]),
  );
  // (d) 邻卡不受影响（单卡降级 ≠ 整页白屏）
  await expect(page.locator(".thermo")).toBeVisible();
  await expect(page.locator(".sentiment-ladder")).toBeVisible();
});

test("盘中回落收盘时卡头如实显示回落文案", async ({ page }) => {
  await routeSentiment(page, {
    ladderIntraday: { ...INTRADAY_LADDER, as_of_label: "盘中不可用，已回落收盘" },
  });
  await page.goto("/market");
  await page.getByRole("tab", { name: "短线情绪" }).click();
  await page
    .locator('[data-testid="sentiment-mode-switch"]')
    .locator(".ant-segmented-item")
    .filter({ hasText: "盘中" })
    .click();
  await expect(page.locator(".section-card__asof-label")).toHaveText("盘中不可用，已回落收盘");
});

test("分时序列为空时渲染空态而非崩溃", async ({ page }) => {
  await routeSentiment(page, { points: [] });
  await page.goto("/market");
  await page.getByRole("tab", { name: "短线情绪" }).click();
  await page
    .locator('[data-testid="sentiment-mode-switch"]')
    .locator(".ant-segmented-item")
    .filter({ hasText: "盘中" })
    .click();
  await expect(page.locator('[data-testid="sentiment-intraday-empty"]')).toBeVisible();
  await expect(page.locator('[data-testid="sentiment-intraday-chart"] svg')).toHaveCount(0);
});

test("分时序列涨停家数恒定时不产生 NaN 路径", async ({ page }) => {
  // max === min：朴素归一化会 0/0 → NaN，整条路径失效。此用例守住 y 域退化分支。
  await routeSentiment(page, {
    points: [
      { id: 1, trade_date: "2026-09-08", captured_at: "2026-09-08T02:35:00+00:00",
        zt_count: 50, dt_count: 1, zb_count: 8, max_streak: 3 },
      { id: 2, trade_date: "2026-09-08", captured_at: "2026-09-08T02:40:00+00:00",
        zt_count: 50, dt_count: 1, zb_count: 8, max_streak: 3 },
    ],
  });
  await page.goto("/market");
  await page.getByRole("tab", { name: "短线情绪" }).click();
  await page
    .locator('[data-testid="sentiment-mode-switch"]')
    .locator(".ant-segmented-item")
    .filter({ hasText: "盘中" })
    .click();
  const chart = page.locator('[data-testid="sentiment-intraday-chart"]');
  await expect(chart.locator("svg")).toBeVisible();
  await expect(chart.locator("path.intraday__line")).not.toHaveAttribute("d", /NaN/);
});

// ───────────────────────────────────────────────────────────────────────────
// 返回键必须回到「原来的界面」：Market 的分类 Tab 是 URL 状态（`?tab=`），不是组件内存态。
// 回归背景（用户反馈）：/market → 短线情绪 → 点个股 → 浏览器返回，永远落回默认「指数总览」
// —— 因为 `/market` 与 `/company/:symbol` 是兄弟路由，进个股页会卸载 MarketPage，
// 返回时组件以 `useState("overview")` 重新挂载。此用例把"返回后仍在原 Tab"钉死。
// ───────────────────────────────────────────────────────────────────────────
test("从短线情绪进个股，浏览器返回仍停在短线情绪 Tab", async ({ page }) => {
  await routeSentiment(page);
  await page.goto("/market");
  // 默认 Tab 不写参数（`navigate("/market")` 与既有 `toHaveURL(/\/market$/)` 依赖这一条）
  expect(new URL(page.url()).search).toBe("");
  await page.getByRole("tab", { name: "短线情绪" }).click();
  // Tab 必须写进 URL，否则返回时无从还原
  await expect(page).toHaveURL(/[?&]tab=sentiment/);
  const firstStock = page.locator(".ladder-stock").first();
  await expect(firstStock).toBeVisible();

  await firstStock.click();
  await expect(page).toHaveURL(/\/company\//);

  await page.goBack();
  await expect(page).toHaveURL(/[?&]tab=sentiment/);
  await expect(
    page.getByTestId("market-tabs").getByRole("tab", { name: "短线情绪" }),
  ).toHaveAttribute("aria-selected", "true");
  // 不只是 Tab 高亮：内容必须真的回来了
  await expect(page.locator(".ladder-stock").first()).toBeVisible();
});
