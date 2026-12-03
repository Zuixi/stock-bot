import { expect, test } from "@playwright/test";
import {
  TRIPLET_LABEL,
  TRIPLET_ORDER,
  TRIPLET_WIDTH,
} from "../src/shared/ui/instrumentTriplet";

/**
 * 市场数据面 E2E（依赖运行中的 docker 栈，数据为实盘源）。
 * - 全球市场区块：亚洲/美洲 Tab 与指数徽章卡（30日 sparkline）
 * - 全球指数详情页：/index/N225 指数历史行情卡
 * - 板块主力资金流卡：行业/概念 Segmented 切换
 * - 数据面卡：龙虎榜表格列头 / 公告快讯 List
 * - 个股详情页：相关数据卡（回购视图表格）
 * 数据面为活栈采集（非交易时段资金流为空态属正常），用例断 UI 结构不断数值；
 * 数据缺失时按既有惯例 test.skip() 优雅跳过，勿删用例。
 */

const expect15s = expect.configure({ timeout: 15_000 });

test.describe("市场数据面", () => {
  test("全球市场：亚洲/美洲 Tab 与指数卡", async ({ page }) => {
    const resp = await page.request.get("/api/v1/market/global-indices");
    test.skip(!resp.ok(), "global-indices 端点不可用，跳过");
    const indices = await resp.json();
    test.skip(!Array.isArray(indices) || indices.length === 0, "全球指数数据为空，跳过");

    await page.goto("/market");
    await expect15s(page.getByRole("tab", { name: "亚洲" })).toBeVisible();
    await expect15s(page.getByText("日经225")).toBeVisible();
    await page.getByRole("tab", { name: "美洲" }).click();
    await expect15s(page.getByText("道琼斯")).toBeVisible();
    // antd Tabs 已激活的 pane 保持挂载（隐藏不卸载），断"不可见"而非"不在 DOM"
    await expect15s(page.getByText("日经225")).toBeHidden();
  });

  test("全球指数详情页", async ({ page }) => {
    await page.goto("/index/N225");
    // 指数数据缺失时页面渲染 404 Result —— 优雅跳过
    const notFound = page.getByText("未找到该指数");
    const card = page.locator(".ant-card").filter({ hasText: "指数历史行情" });
    await expect15s(notFound.or(card).first()).toBeVisible();
    test.skip(await notFound.isVisible(), "指数 N225 数据缺失，跳过");
    await expect15s(card).toBeVisible();
  });

  test("板块资金流：行业/概念切换", async ({ page }) => {
    await page.goto("/market");
    // 「板块主力资金流」卡住在「A股全景」分区（去重后全页仅此一张，见 marketLayout 的同名用例）；
    // 2026-11-12 工作台化后 `?tab=` 是真过滤，切错分区就根本不会挂载这张卡。
    await page.getByRole("tab", { name: "A股全景" }).click();
    const card = page.locator(".ant-card").filter({ hasText: "板块主力资金流" });
    await expect15s(card).toBeVisible();
    await card.locator(".ant-segmented-item").filter({ hasText: "概念" }).click();
    await expect15s(card.locator(".ant-segmented-item").filter({ hasText: "概念" })).toHaveClass(
      /ant-segmented-item-selected/,
    );
  });

  test("数据面：Tab 表格", async ({ page }) => {
    await page.goto("/market");
    // Stage C：数据面迁移至同名分类 Tab 下（先切顶层 Tab 再点内层龙虎榜）
    await page.getByRole("tab", { name: "数据面" }).click();
    await page.getByRole("tab", { name: "龙虎榜", exact: true }).click();
    const board = page.locator(".ant-card").filter({ hasText: "数据面" });
    await expect15s(board.locator("thead th").filter({ hasText: "上榜原因" })).toBeVisible();

    /**
     * P1-2：**指标三元组契约**（最新价 → 涨跌额 → 涨跌幅，右对齐 + 固定列宽）。
     *
     * 为什么断言在 `thead` 且先收进 `board`（这张卡）：三元组现在出现在多张清单
     * （榜单/自选/龙虎榜/…），全局 `getByText("涨跌幅")` 会撞 strict mode。
     *
     * 断言的是**列位与列宽**这两条契约本身，不是数值——数值来自实盘（会变），
     * 而"哪一列在哪、有多宽、往哪对齐"是结构与设计契约，与数据无关，故这条用例
     * 保持"断 UI 结构不断数值"的既有纪律。
     *
     * 列宽取自 `src/shared/ui/instrumentTriplet.ts`（**import 常量的用意**：断言的是
     * "渲染出来的几何 == 声明的契约"，而不是把数字在 spec 里再抄一遍——抄一遍的话
     * 实现漂移时 spec 会跟着漂）。1440 视口给容器留出余量，余量由"余量列"吸收，
     * 三元组三列按声明值逐列精确（见 `WatchlistTable` 的 MIN_TABLE_WIDTH 注释）。
     */
    await page.setViewportSize({ width: 1440, height: 900 });
    const heads = board.locator(".ant-table-thead th");
    const labels = (await heads.allInnerTexts()).map((t) => t.trim());
    const first = labels.indexOf(TRIPLET_LABEL[TRIPLET_ORDER[0]]);
    expect(first, `龙虎榜表头里找不到「${TRIPLET_LABEL[TRIPLET_ORDER[0]]}」：实际 ${JSON.stringify(labels)}`)
      .toBeGreaterThanOrEqual(0);
    expect(
      labels.slice(first, first + TRIPLET_ORDER.length),
      `三元组不齐/乱序：实际 ${JSON.stringify(labels)}`
    ).toEqual(TRIPLET_ORDER.map((m) => TRIPLET_LABEL[m]));
    for (let i = 0; i < TRIPLET_ORDER.length; i += 1) {
      const th = heads.nth(first + i);
      const member = TRIPLET_ORDER[i];
      await expect(th, `${TRIPLET_LABEL[member]} 列没有右对齐`).toHaveCSS("text-align", "right");
      const box = await th.boundingBox();
      expect(
        Math.round(box?.width ?? -1),
        `${TRIPLET_LABEL[member]} 列宽 ${box?.width} ≠ 三元组契约 ${TRIPLET_WIDTH[member]}px`
      ).toBe(TRIPLET_WIDTH[member]);
    }

    await page.getByRole("tab", { name: "公告快讯" }).click();
    await expect15s(board.locator(".ant-list")).toBeVisible();
  });

  test("个股相关数据卡", async ({ page }) => {
    await page.goto("/stock/600519");
    // 个股不存在时页面渲染 404 Result —— 优雅跳过
    const notFound = page.getByText("未找到该股票");
    const card = page.locator(".ant-card").filter({ hasText: "相关数据" });
    await expect15s(notFound.or(card).first()).toBeVisible();
    test.skip(await notFound.isVisible(), "个股 600519 数据缺失，跳过");
    await expect15s(card).toBeVisible();
    await card.locator(".ant-segmented-item").filter({ hasText: "回购" }).click();
    await expect15s(card.locator("table")).toBeVisible();
  });
});

/**
 * Phase 1 Task 9：市场卡片必须自证「数据截至何时 + 什么口径」。
 *
 * 断言分两档：
 * - 活栈档（真实端点）：按日聚合卡显示「数据截至」+ 口径徽标（收盘/未完整/按最近完整日三选一，
 *   避免把「今天恰好不完整」写成假红）；纯实时卡（A股核心指数）不得谎报日级口径。
 * - mock 档：回落（`as_of_quality=fallback`）与北向停更（`source_status=discontinued`）
 *   两个分支当日数据形态不保证命中，故用 route mock 固定。
 *
 * mock 载荷与真实端点**同键集**（best-practices：手写 mock 只锁得住前端自己的假设）：
 * 先实抓一份活响应，只覆写「口径」字段，条数/分桶/其余键全部来自真实快照。
 */
async function mockFallbackDistribution(page: import("@playwright/test").Page) {
  const resp = await page.request.get("/api/v1/market/distribution");
  const live = resp.ok() ? await resp.json() : { items: [] };
  await page.route("**/api/v1/market/distribution", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ...live,
        as_of: "2026-09-08",
        as_of_quality: "fallback",
        as_of_reason: "latest_day_incomplete",
      }),
    })
  );
}

/**
 * 未解析出判据日：后端 `get_distribution` 的 docstring 明确「an unresolved day must not
 * render as eleven zero-count buckets」，即此时 `items: []`（**而不是** 11 个 0 桶）。
 * 本 mock 覆写为那个真实形态，用来钉住「空 items **不得**渲染成 上涨 0 只 / 下跌 0 只」。
 */
async function mockUnresolvedDistribution(page: import("@playwright/test").Page) {
  await page.route("**/api/v1/market/distribution", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        as_of: null,
        as_of_quality: "unavailable",
        as_of_reason: "no_latest_complete_day",
        items: [],
      }),
    })
  );
}

/** 同上：北向信封同样实抓后只覆写停更标注，避免手写形状与后端漂移。 */
async function mockDiscontinuedNorthbound(page: import("@playwright/test").Page) {
  const resp = await page.request.get("/api/v1/market/northbound?days=30");
  const live = resp.ok() ? await resp.json() : { items: [] };
  await page.route("**/api/v1/market/northbound*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ...live, as_of: "2026-09-07", stale_days: 10, source_status: "discontinued" }),
    })
  );
}

test.describe("市场卡片口径标注", () => {
  test("A股全景/资金流向卡片显示「数据截至」与口径徽标", async ({ page }) => {
    const resp = await page.request.get("/api/v1/market/distribution");
    test.skip(!resp.ok(), "distribution 端点不可用，跳过");
    const body = await resp.json();
    test.skip(!body?.as_of, "库内无行情（as_of 为空），跳过");

    await page.goto("/market");
    await page.getByRole("tab", { name: "A股全景" }).click();
    // 四张按日聚合卡（A股全景三张 + 板块主力资金流那张）——工作台化后它们同在一个分区里，
    // `:visible` 过滤器因此不再是"绕过隐藏面板"，只是把断言钉在用户真能看到的那张上。
    //
    // ⚠️ `:visible` 的来历（P1-1 第二轮后**语义已变，但过滤器仍然保留**）：
    // 第一刀时「板块主力资金流」在 A股全景与资金流向两个 Tab 各有一张（刻意重复），
    // AntD 把非激活 Tab 的 children 留在 DOM 里（`display: none`），故裸选择器会命中两张、
    // `.first()` 落到隐藏的那张。第二轮改为**分区堆叠**并把该卡**去重**（全页恰好一张，
    // 落在 A股全景分区，见 `marketLayout.spec.ts` 的「第二轮」用例），于是这里已不存在
    // 双命中问题。`:visible` **不是**放宽断言、也不删：它把断言钉在"用户真能看到的那张"上
    // （比 `.first()` 更贴近本用例的原意），且仍然能抓住"卡在别处、当前屏根本没有"。
    // 末尾那次「切到资金流向」保留：它是用户路径的一部分，且验证了堆叠后该卡**依然可见**。
    for (const title of ["A股涨跌分布", "板块热力图", "A股热门板块"]) {
      const card = page.locator(".ant-card:visible").filter({ hasText: title });
      await expect15s(card.getByText(/数据截至/).first()).toBeVisible();
      await expect15s(card.getByText(/收盘|未完整|按最近完整日/).first()).toBeVisible();
    }
    // 「板块主力资金流」就在当前分区（A股全景），不需要再切 Tab —— 切到资金流向反而会把它卸载。
    const moneyflow = page.locator(".ant-card:visible").filter({ hasText: "板块主力资金流" });
    await expect15s(moneyflow.getByText(/数据截至/).first()).toBeVisible();
    // 快照陈旧度：`stale_days > 0` 才显示「N 天前」徽标，`= 0`（当日快照已写入）**按设计不加**
    // （见 FreshnessNote 契约）。两个分支都要断言——只断 >0 分支会在盘后采集落当日数据后假红。
    const mf = await (await page.request.get("/api/v1/market/sector-moneyflow")).json();
    if ((mf?.stale_days ?? 0) > 0) {
      await expect15s(moneyflow.getByText(/\d+ 天前/).first()).toBeVisible();
    } else {
      await expect15s(moneyflow.getByText(/\d+ 天前/)).toHaveCount(0);
    }
  });

  test("纯实时卡不谎报日级口径", async ({ page }) => {
    await page.goto("/market");
    const coreIndex = page.locator(".ant-card").filter({ hasText: "A股核心指数" });
    await expect15s(coreIndex).toBeVisible();
    await expect(coreIndex.getByText(/数据截至/)).toHaveCount(0);
  });

  test("回落口径卡片标注「按最近完整日」且不重复判据日", async ({ page }) => {
    await mockFallbackDistribution(page);
    await page.goto("/market");
    await page.getByRole("tab", { name: "A股全景" }).click();
    const card = page.locator(".ant-card").filter({ hasText: "A股涨跌分布" });
    await expect15s(card.getByText(/数据截至\s*9月8日/).first()).toBeVisible();
    await expect15s(card.getByText("按最近完整日").first()).toBeVisible();
    // 去重裁决：日期归「数据截至」行独有，徽标不得复述（否则一屏两个日子）
    const asofLine = card.locator(".section-card__asof").first();
    expect((await asofLine.innerText()).match(/9月8日/g) ?? []).toHaveLength(1);
    await expect(card.getByText(/回落至/)).toHaveCount(0);
  });

  test("北向停更分支显示「数据源已停更」", async ({ page }) => {
    await mockDiscontinuedNorthbound(page);
    await page.goto("/market");
    await page.getByRole("tab", { name: "资金流向" }).click();
    const card = page.locator(".ant-card").filter({ hasText: "北向资金" });
    await expect15s(card.getByText(/数据截至\s*9月7日/).first()).toBeVisible();
    await expect15s(card.getByText("数据源已停更").first()).toBeVisible();
    // stale_days=10 → 「10 天前」
    await expect15s(card.getByText(/10 天前/).first()).toBeVisible();
  });

  test("短线情绪三卡显示「数据截至」与口径徽标", async ({ page }) => {
    const resp = await page.request.get("/api/v1/market/limit-up-ladder");
    test.skip(!resp.ok(), "limit-up-ladder 端点不可用，跳过");
    const body = await resp.json();
    test.skip(!body?.as_of, "梯队无 as_of（库内无行情），跳过");

    await page.goto("/market");
    await page.getByRole("tab", { name: "短线情绪" }).click();
    for (const title of ["连板梯队", "申万三级最高板", "昨日涨停今日表现"]) {
      const card = page.getByTestId(`section-${title}`);
      await expect15s(card.getByText(/数据截至/).first()).toBeVisible();
      await expect15s(card.getByText(/收盘|未完整|按最近完整日/).first()).toBeVisible();
    }
  });

  test("未解析出判据日不渲染 0 只（items:[] 走空态而非全 0 桶）", async ({ page }) => {
    await mockUnresolvedDistribution(page);
    await page.goto("/market");
    await page.getByRole("tab", { name: "A股全景" }).click();
    const card = page.locator(".ant-card").filter({ hasText: "A股涨跌分布" });
    await expect15s(card.getByTestId("distribution-empty")).toBeVisible();
    // 核心断言：不得出现"上涨 0 只 / 下跌 0 只"，也不得出现空图
    await expect(card.getByText(/上涨\s*0\s*只/)).toHaveCount(0);
    await expect(card.getByText(/下跌\s*0\s*只/)).toHaveCount(0);
    await expect(card.locator("canvas")).toHaveCount(0);
  });
});
