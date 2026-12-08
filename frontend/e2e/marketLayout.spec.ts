import { test, expect as baseExpect } from "@playwright/test";

/**
 * `/market` 工作台信息密度 E2E（Phase 0.4，**先写先红**）。
 *
 * 依据：2026-10-13 全站设计评审实测三条——
 * 1. 「数据版图」钉在每个 Tab 底部（约 800px × 11 行，5 个 Tab 各看一遍）→ 不得出现在工作台；
 * 2. 「申万行业网格」与「行业分类（申万）」同屏渲染两遍 31 个行业（信息等价）→ 标题只许出现 1 次；
 * 3. `market-page-head` 的副标题是**手写字面量**（`全球指数 · A股全景 · 资金流向 · 龙虎榜/大宗/解禁/回购`），
 *    与 Tab labels 不同源 → 必须 === `items.map(i => i.label).join(" · ")`。
 *
 * 断言纪律（计划 §1 两个已知坑 + §2 0.4 的补充）：
 * - **负向断言（"页面不含数据版图"）在 loading 窗口内恒真**：故先 `networkidle`，再显式等
 *   该 Tab 的**锚点卡片**出现（文案锚点，非 `data-testid`），最后才断言"不含"。
 * - **计数用结构选择器**：`locator(选择器, { hasText })` 的 `toHaveCount(1)`，
 *   不用全局 `getByText`（中文文案在 SVG `<title>`、图例、嵌套容器里会重复）。
 * - **锚点卡片按 Tab 分别指定**：等的是"这个 Tab 真的渲染出来了"的证据，
 *   不是固定 sleep。
 *
 * 预期红（Phase 0 完成判据）：第 3 条**立即失败**（副标题字面量 ≠ Tab labels 拼接）。
 * 第 1、2 条在**当前分支**上已经是绿的——「数据版图」卡片早于本计划落地前就被
 * `1efe65a chore(market): 移除「数据版图」静态矩阵` 移出市场页（只保留在 landing）。
 * 该事实写入 task-23 报告：0.4 的红是 1 条不是 3 条，原因是**计划撰写时间早于那次移除**，
 * 不是断言写错。保留第 1 条断言，它的价值转为"回归闸"（不许把矩阵再加回工作台）。
 */

const expect = baseExpect.configure({ timeout: 15_000 });

interface TabCase {
  /** Tab label（与 `market/index.tsx` 的 items[].label 同源） */
  label: string;
  /** 该 Tab 渲染后必然出现的**文案锚点**（用来等请求终态，而非固定 sleep） */
  anchor: string;
}

const TABS: TabCase[] = [
  { label: "海外市场", anchor: "美国市场" },
  { label: "大宗商品", anchor: "工业金属" },
  { label: "外汇市场", anchor: "美元指数" },
  { label: "A股市场", anchor: "申万行业网格" },
  { label: "数据面", anchor: "龙虎榜" },
  { label: "短线情绪", anchor: "涨停" },
];

/** 等 Tab 真正渲染：networkidle（有界）+ 锚点文案出现。两者都有界，避免 flaky。 */
async function settledOn(page: import("@playwright/test").Page, tab: string, anchor: string) {
  await page.getByTestId("market-tabs").getByRole("tab", { name: tab, exact: true }).click();
  await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
  await expect(page.getByText(anchor, { exact: false }).first()).toBeVisible();
}

test.describe("/market 工作台：去重复与口径同源", () => {
  test("每个 Tab 下页面文本都不含「数据版图」", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/market", { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});

    for (const { label, anchor } of TABS) {
      await settledOn(page, label, anchor);
      // ⚠️ **Phase 1 收窄作用域（断言没被放宽，只是变精确）**：原先这里是全局
      // `page.getByText("数据版图")`。§W1.2 给一级导航补了模块内二级树之后，`/market`
      // 的侧栏会出现一个**导航节点**叫「数据版图」（它就是新页的入口名），全局匹配会命中
      // 侧栏标签 → ② 假红（实测：恰好 1 个命中，且 `closest('[data-testid=module-side-nav]')` 为真）。
      // ② 要守的是「工作台**正文**不再渲染那张矩阵」，导航标签是另一回事（它由 `MODULE_TREES`
      // 驱动，不是被搬回来的矩阵）。故**按容器身份**排除，而不是按文案排除——把矩阵搬回正文
      // 仍然会被抓住。为什么不用 `locator.filter({ hasNot })`：实测它在 1.62.1 上**不过滤**
      // （命中数仍为 1，假红照旧），故这里显式在浏览器里判容器身份，判据写死、可复核。
      const bodyHits = await page.evaluate(() => {
        const NAV = '[data-testid="primary-nav"],[data-testid="module-side-nav"],[data-testid="nav-drawer"]';
        const walk = (root: Element): string[] => {
          const out: string[] = [];
          for (const el of Array.from(root.querySelectorAll("*"))) {
            if (el.closest(NAV)) continue; // 导航容器内的文案不算工作台正文
            const own = Array.from(el.childNodes)
              .filter((n) => n.nodeType === Node.TEXT_NODE)
              .map((n) => n.textContent ?? "")
              .join("");
            if (own.includes("数据版图")) out.push(el.tagName + "." + String(el.className));
          }
          return out;
        };
        return walk(document.body);
      });
      // 判据是"正文里 0 处"，且**打印命中元素**便于排障（不是恒真的空断言）
      expect(
        bodyHits,
        `Tab「${label}」正文仍渲染「数据版图」（命中 ${bodyHits.join("、")}）——它应迁出工作台（§2.1）`
      ).toEqual([]);
    }
  });

  // ⚠️ 本用例此前是**空转的**：它数的是 `.ant-card-head-title` 里文案为「申万行业网格」的数量，
  // 而冗余的第二份列表标题是「行业分类（申万）」——文案不同，所以永远数到 1、永远通过。
  // 改为数「**渲染整份 31 行业列表的容器**」的数量（结构锚点，与标题文案无关）。
  test("同屏只渲染一份 31 行业列表（§2.2 要求二选一）", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/market?tab=ashare", { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
    await expect(page.locator(".sw-grid").first()).toBeVisible(); // 先确认等到了目标区块

    // 一个"行业区块" = 渲染整份 31 行业列表的容器：瓦片网格（.sw-grid）
    // 或列表卡（.industry-level1-link，§2.2 删除前的形态）。
    const blocks = async () =>
      (await page.locator(".sw-grid").count()) +
      (await page.locator(".industry-level1-link").count());

    expect(await blocks(), "31 行业被等价渲染了两遍（§2.2 要求二选一）").toBe(1);

    // 正对照：注入第二份列表后，同一个 blocks() 必须读到 2。
    // 没有这一步，上一条断言无法与"选择器写错了、永远数到 1"区分开（旧写法就是这么失灵的）。
    await page.locator(".sw-grid").first().evaluate((node) => {
      node.parentElement?.appendChild(node.cloneNode(true));
    });
    expect(await blocks(), "正对照失败：计数断言是空转的（计数没跟着 DOM 变）").toBe(2);
  });

  test("market-page-head 副标题 === Tab labels 以 ` · ` 拼接（同源）", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/market", { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});

    // Tab labels 只取 `market-tabs` 自己的 nav（页面里还有「亚洲/美洲」等嵌套 Segmented，
    // 全局 `.ant-tabs-tab` 会把它们一起抓进来）
    const labels = (
      await page.locator('[data-testid="market-tabs"] > .ant-tabs-nav .ant-tabs-tab').allInnerTexts()
    ).map((t) => t.trim());
    expect(labels.length, "未能读到 Tab labels（选择器失效）").toBeGreaterThan(0);

    const subtitle = (await page.locator(".market-page-head .ant-typography-secondary").innerText()).trim();
    expect(
      subtitle,
      `副标题与 Tab 不同源：副标题 =「${subtitle}」，Tab labels 拼接 =「${labels.join(" · ")}」` +
        `（§2.3 要求 items.map(i => i.label).join(" · ")）`
    ).toBe(labels.join(" · "));
  });
});

/**
 * P1-1 第一刀：A股全景第一行的三面板并排（对标产品行情中心的「三面板一行」形态）。
 *
 * **作用域纪律**（计划 §1 的已知坑）：`板块主力资金流` 这个名字在本页会出现**多次**
 * —— 分区维度条里写着「③ 板块主力资金流 · 末完整日净流入 Top10」，卡片卡头也写着它。
 * 因此这里的定位器一律先收进 `[data-testid="market-section-panorama"]` 再数卡 ——
 * 全局 `getByText` 会同时命中维度条文案与卡头（中文文案在 SVG `<title>`、图例、嵌套容器里
 * 也会重复），计数与几何都会失真。
 *
 * P1-1 第二轮更新：本文件原先还记着「资金流向 Tab 里也有一张同名牌，属已知重复」——
 * 那条**已经作废**（`SectorMoneyflowCard` 现在全页**恰好一张**，见下方「第二轮」用例）。
 * 作用域仍必须保留，理由换成上面那条（同名的维度条文案），与"两个 Tab 各一张"无关了。
 */
const PANORAMA_SECTION = '[data-testid="market-section-ashare"]';

/** 广度与资金两块并排面板的卡头标题（热力图已升级为独立全宽个股+板块行）。 */
const PANORAMA_PANEL_TITLES = ["A股涨跌分布", "板块主力资金流"] as const;

/** 并排两块面板的卡（按标题顺序返回，作用域限定在 A 股市场分区壳内）。 */
function panoramaRow(page: import("@playwright/test").Page): import("@playwright/test").Locator {
  return page
    .locator(`${PANORAMA_SECTION} .ant-card`)
    .filter({ has: page.locator(":scope > .ant-card-head") })
    .filter({ hasText: /A股涨跌分布|板块主力资金流/ });
}

test.describe("P1-1：A股市场广度与资金流面板（并排 / 堆叠 / 各自口径）", () => {
  test("1440 下两块面板并排（同一 y、x 递增），且各带自己的「数据截至」", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/market?tab=ashare", { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
    await expect(page.locator(".sw-grid").first()).toBeVisible(); // 等到目标 Tab 真的渲染完

    await expect(
      panoramaRow(page),
      "A股涨跌分布与板块主力资金流未组成两栏并排"
    ).toHaveCount(PANORAMA_PANEL_TITLES.length);

    for (const title of PANORAMA_PANEL_TITLES) {
      const card = page.locator(`${PANORAMA_SECTION} .ant-card`).filter({ hasText: title });
      await expect(card, `面板「${title}」不在分区壳内`).toHaveCount(1);
      await expect(
        card.getByText(/数据截至/).first(),
        `面板「${title}」缺自己的「数据截至」`
      ).toBeVisible();
    }

    await expect(
      page.locator(`${PANORAMA_SECTION} .ant-card`).filter({ hasText: "A股涨跌分布" })
        .getByText(/收盘|未完整|按最近完整日/).first(),
      "面板「A股涨跌分布」缺口径徽标"
    ).toBeVisible();
    const perfResp = await page.request.get("/api/v1/market/sw-industry/performance?limit=31");
    expect(perfResp.ok(), "行业涨跌端点不可用，本用例无法判定徽标口径").toBeTruthy();
    const perf = (await perfResp.json()) as { as_of_quality?: string | null };
    const expectQualityBadge = perf.as_of_quality ? 1 : 0;
    await expect(
      page.locator(`${PANORAMA_SECTION} .ant-card`).filter({ hasText: "板块主力资金流" })
        .locator(".section-card__quality"),
      `板块主力资金流卡的徽标必须与 payload 自洽（as_of_quality=${String(perf.as_of_quality)}）`
    ).toHaveCount(expectQualityBadge);

    const boxes = await Promise.all(
      PANORAMA_PANEL_TITLES.map(async (title) => {
        const box = await page.locator(`${PANORAMA_SECTION} .ant-card`).filter({ hasText: title }).boundingBox();
        expect(box, `面板「${title}」没有 boundingBox`).not.toBeNull();
        return box!;
      })
    );
    const xOf = boxes.map((b) => Math.round(b.x));
    const yOf = boxes.map((b) => Math.round(b.y));
    const wOf = boxes.map((b) => Math.round(b.width));
    const diag = `x=[${xOf.join(", ")}] y=[${yOf.join(", ")}] w=[${wOf.join(", ")}]`;
    expect(yOf[0], `两块面板不并排：${diag}`).toBe(yOf[1]);
    expect(xOf[0], `面板顺序不是 涨跌分布 → 资金流：${diag}`).toBeLessThan(xOf[1]);
    expect(Math.min(...wOf), `两栏宽度不足：${diag}`).toBeGreaterThan(400);
    expect(Math.max(...wOf) - Math.min(...wOf), `两栏宽度不等：${diag}`).toBeLessThan(4);

    await page
      .locator(`${PANORAMA_SECTION} .ant-card`)
      .filter({ hasText: "A股涨跌分布" })
      .evaluate((node) => node.parentElement?.appendChild(node.cloneNode(true)));
    expect(
      await panoramaRow(page).count(),
      "正对照失败：克隆一块面板后计数没变 —— 计数断言是空转的"
    ).toBe(PANORAMA_PANEL_TITLES.length + 1);
  });

  test("390 下两块面板各自独占一行（1-up 堆叠），且页面不横向溢出", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 900 });
    await page.goto("/market?tab=ashare", { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
    await expect(page.locator(".sw-grid").first()).toBeVisible();

    await expect(panoramaRow(page)).toHaveCount(PANORAMA_PANEL_TITLES.length);
    const boxes = await Promise.all(
      PANORAMA_PANEL_TITLES.map(async (title) => {
        const box = await page
          .locator(`${PANORAMA_SECTION} .ant-card`)
          .filter({ hasText: title })
          .boundingBox();
        expect(box, `面板「${title}」没有 boundingBox`).not.toBeNull();
        return box!;
      })
    );
    expect(boxes[0].x, "390 下第一块起点不一致").toBeCloseTo(boxes[1].x, 0);
    expect(boxes[0].y, "390 下未堆叠（1-up 失效）").toBeLessThan(boxes[1].y);
    for (const [i, box] of boxes.entries()) {
      expect(
        Math.round(box.x + box.width),
        `面板「${PANORAMA_PANEL_TITLES[i]}」超出 390 视口（x+w = ${Math.round(box.x + box.width)}）`
      ).toBeLessThanOrEqual(391);
    }
  });
});

const SECTION_IDS = [
  "global",
  "commodities",
  "fx",
  "ashare",
  "dataface",
  "sentiment",
  "lifecycle",
] as const;
const SECTION_LABELS: Record<(typeof SECTION_IDS)[number], string> = {
  global: "海外市场",
  commodities: "大宗商品",
  fx: "外汇市场",
  ashare: "A股市场",
  dataface: "数据面",
  sentiment: "短线情绪",
  lifecycle: "热度追踪",
};
function sectorMoneyflowCard(page: import("@playwright/test").Page): import("@playwright/test").Locator {
  return page
    .locator(".ant-card")
    .filter({ has: page.locator(":scope > .ant-card-head", { hasText: "板块主力资金流" }) });
}

async function rowBottoms(page: import("@playwright/test").Page): Promise<number[]> {
  return page.evaluate(
    (titles: string[]) => {
      const scope = document.querySelector('[data-testid="market-section-ashare"]');
      if (!scope) return titles.map(() => -1);
      const content = document.querySelector(".ant-layout-content");
      const offset = window.scrollY + (content ? content.scrollTop : 0);
      return titles.map((title) => {
        const card = Array.from(scope.querySelectorAll(".ant-card")).find((el) =>
          (el.querySelector(".ant-card-head-title")?.textContent ?? "").includes(title)
        );
        return card ? Math.round(card.getBoundingClientRect().bottom + offset) : -1;
      });
    },
    [...PANORAMA_PANEL_TITLES]
  );
}

test.describe("宏观到微观重构：全分区堆叠 / 去重 / 高度平衡", () => {
  test("所有分区同屏堆叠（都在 DOM 且可见，纵向顺序 = 导航顺序）", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/market?tab=ashare", { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
    await expect(page.locator(".sw-grid").first()).toBeVisible();

    const sections = page.locator("section.market-section");
    await expect(sections, `分区数量 ≠ ${SECTION_IDS.length}`).toHaveCount(SECTION_IDS.length);

    const ys: number[] = [];
    for (const key of SECTION_IDS) {
      const section = page.locator(`[data-testid="market-section-${key}"]`);
      await expect(section, `分区「${SECTION_LABELS[key]}」不可见`).toBeVisible();
      const box = await section.boundingBox();
      expect(box, `分区「${SECTION_LABELS[key]}」没有 boundingBox`).not.toBeNull();
      ys.push(Math.round(box!.y));
    }
    for (let i = 1; i < ys.length; i += 1) {
      expect(ys[i], `分区纵向顺序不对：y=[${ys.join(", ")}]`).toBeGreaterThan(ys[i - 1]);
    }

    await sections.first().evaluate((node) => node.parentElement?.appendChild(node.cloneNode(true)));
    await expect(sections).toHaveCount(SECTION_IDS.length + 1);
  });

  test("板块主力资金流全页恰好 1 张，且落在 A股市场分区（去重）", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/market?tab=ashare", { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
    await expect(page.locator(`${PANORAMA_SECTION} .sw-grid`).first()).toBeVisible();

    const inPage = page.locator(".market-section .ant-card").filter({
      has: page.locator(":scope > .ant-card-head", { hasText: "板块主力资金流" }),
    });
    await expect(inPage).toHaveCount(1);
    await expect(
      page.locator(`${PANORAMA_SECTION} .ant-card`).filter({
        has: page.locator(":scope > .ant-card-head", { hasText: "板块主力资金流" }),
      })
    ).toHaveCount(1);

    await sectorMoneyflowCard(page)
      .first()
      .evaluate((node) => node.parentElement?.appendChild(node.cloneNode(true)));
    await expect(inPage).toHaveCount(2);
  });

  test("1440 下涨跌分布与主力资金流两块面板底边齐平（bottom 极差 ≤ 80px）", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/market?tab=ashare", { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
    await expect(panoramaRow(page)).toHaveCount(PANORAMA_PANEL_TITLES.length);

    const bottoms = await rowBottoms(page);
    expect(bottoms.every((b) => b > 0), `面板没量全：bottom=[${bottoms.join(", ")}]`).toBe(true);
    const spread = Math.max(...bottoms) - Math.min(...bottoms);
    expect(spread, `底边极差 ${spread}px > 80px`).toBeLessThanOrEqual(80);

    await sectorMoneyflowCard(page)
      .first()
      .evaluate((node) => {
        (node as HTMLElement).style.minHeight = "760px";
      });
    const stretched = await rowBottoms(page);
    const stretchedSpread = Math.max(...stretched) - Math.min(...stretched);
    expect(stretchedSpread).toBeGreaterThan(80);
  });

  test("平衡来自「连续性区默认收起」这个折叠，不是删内容（展开必须真的变高）", async ({ page }) => {
    const live = await page.request.get("/api/v1/market/sector-trends");
    test.skip(!live.ok(), "sector-trends 端点不可用，跳过");
    const payload = await live.json();
    test.skip(!Array.isArray(payload?.boards) || payload.boards.length === 0, "连续性子序列无样本，跳过");
    await page.route("**/api/v1/market/sector-trends*", (r) => r.fulfill({ json: payload }));

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/market?tab=ashare", { waitUntil: "domcontentloaded" });
    await page.waitForLoadState("networkidle", { timeout: 10_000 }).catch(() => {});
    await expect(panoramaRow(page)).toHaveCount(PANORAMA_PANEL_TITLES.length);

    const toggle = page.locator(`${PANORAMA_SECTION} [data-testid="sector-continuity-toggle"]`);
    await expect(toggle).toBeVisible();
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(page.locator(`${PANORAMA_SECTION} [data-testid="sector-continuity"]`)).toHaveCount(0);

    const collapsed = await rowBottoms(page);
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(page.locator(`${PANORAMA_SECTION} [data-testid="sector-continuity"]`)).toBeVisible();
    const expanded = await rowBottoms(page);

    const moneyflowIdx = PANORAMA_PANEL_TITLES.length - 1;
    expect(expanded[moneyflowIdx]).toBeGreaterThan(collapsed[moneyflowIdx]);
  });
});
