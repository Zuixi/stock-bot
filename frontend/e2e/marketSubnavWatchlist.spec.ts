import { test, expect } from "@playwright/test";
import type { Page } from "@playwright/test";
/**
 * 市场模块左树 + 自选两级 surface 的回归（2026-11-18，
 * docs/design/market-module-tree-and-watchlist-page.md）。
 *
 * 覆盖四个面：
 * 1. `/market/**` 左侧模块树（8 目的地、板块中心分组、命中叶子高亮且默认展开）；
 *    非 `/market` 页整块不渲染（IA §5.1 第三层只在市场域兑现）。
 * 2. `/market/hot-sectors/:category` 升格「板块中心」标题（路由/语义不变，Ruling 30）。
 * 3. 顶栏「★自选」抽屉：全局可达（公开页也能开），空态诚实，两个入口链接齐。
 * 4. `/watchlist` 独立工作台页：未登录被 RequireAuth 送登录页（带 returnTo）；
 *    登录态渲染清单 + 体检入口卡 + 标签速览（`/me?tab=watchlist` 的能力未删，Ruling 31，
 *    面板级行为由 `userIsolation.spec.ts` 继续覆盖，此处只测页面级形态）。
 *
 * 数据全部 mock（与 userIsolation 同模式）：不依赖后端在线，且避免真实网关 401
 * 触发全局登出把用例弹回登录页（教训见 mock 同源条，best-practices/testing）。
 */

const expectVisible = expect.configure({ timeout: 15_000 });

const mockUser = {
  id: "usr-tree-001",
  username: "user_tree",
  email: "tree@invest.com",
  display_name: "树测试",
  status: "active",
  is_superuser: false,
  roles: ["researcher"],
  permissions: ["stocks:read", "watchlist:manage", "tags:manage"],
  created_at: "2026-11-18T00:00:00Z",
};

/** 会话 + 自选 + 标签 + 体检的最小受控面（/watchlist 页与抽屉的全部读面） */
async function mockAuthedSurface(page: Page) {
  await page.route("**/auth/session", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(mockUser),
    })
  );
  await page.route("**/auth/csrf", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ csrf_token: "csrf-token-test" }),
    })
  );
  await page.route("**/api/v1/watchlists", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      // WatchlistOut[]（items 嵌套）——扁平数组会被前端静默读成空自选（mock 同源条）
      body: JSON.stringify([
        {
          id: "wl-tree-1",
          user_id: mockUser.id,
          name: "我的自选",
          is_default: true,
          created_at: "2026-11-18T00:00:00Z",
          updated_at: "2026-11-18T00:00:00Z",
          items: [],
        },
      ]),
    })
  );
  await page.route("**/api/v1/watchlists/triage", (route) =>
    // fetchTriageBadge 自带 skipAuth：401 只让角标/体检卡显示「暂不可得」，不触发全局登出
    route.fulfill({ status: 401, contentType: "application/json", body: "{}" })
  );
  await page.route("**/api/v1/tags", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([{ tag_name: "观察池", stock_count: 2 }]),
    })
  );
}

test.describe("市场模块树与自选两级 surface", () => {
  // 左树三档形态（≥1200 展开 216px / 992–1199 64px 图标档 / <992 不渲染）：
  // 树与深链用例统一在 1440 宽视口跑「展开档」；三档与手动折叠切换在最后一个用例里单独断言。
  test.use({ viewport: { width: 1440, height: 900 } });

  test("/market 左树八目的地齐、非 /market 页不渲染", async ({ page }) => {
    await page.goto("/market");
    const tree = page.locator('[data-testid="module-side-nav"]');
    await expectVisible(tree).toBeVisible();
    for (const label of ["行情总览", "申万行业", "板块中心", "热力图", "A股排行", "监管雷达", "全球市场", "数据版图"]) {
      await expectVisible(tree.getByText(label, { exact: true })).toBeVisible();
    }

    // 非市场域：整块不渲染（两层布局维持现状）
    await page.goto("/company/000001.SZ");
    await expect(tree).toHaveCount(0);
  });

  test("深链概念板块：分组默认展开、命中叶子高亮、标题为板块中心", async ({ page }) => {
    await page.goto("/market/hot-sectors/concept");
    const tree = page.locator('[data-testid="module-side-nav"]');
    await expectVisible(tree).toBeVisible();
    // 板块中心分组默认展开（defaultOpenKeys = 命中叶子的祖先链）
    await expectVisible(tree.getByText("概念板块", { exact: true })).toBeVisible();
    // 命中叶子高亮
    await expectVisible(
      tree.locator(".ant-menu-item-selected").filter({ hasText: "概念板块" })
    ).toBeVisible();
    // 标题升格「板块中心」（路由不变，Ruling 30）
    await expectVisible(page.locator(".ant-card-head-title").filter({ hasText: "板块中心" })).toBeVisible();
    await expect(page).toHaveURL(/\/market\/hot-sectors\/concept$/);
  });

  test("顶栏★自选抽屉：公开页可开、空态诚实、两入口齐", async ({ page }) => {
    await page.goto("/market");
    const trigger = page.locator('[data-testid="watchlist-drawer-trigger"]');
    await expectVisible(trigger).toBeVisible();
    await trigger.click();
    const drawer = page.locator('[data-testid="watchlist-drawer"]');
    await expectVisible(drawer).toBeVisible();
    await expectVisible(drawer.locator(".ant-drawer-title").filter({ hasText: "我的自选" })).toBeVisible();
    // 本地空自选：诚实空态（不伪造行）
    await expectVisible(drawer.getByText("暂未添加自选股")).toBeVisible();
    await expectVisible(drawer.locator("a").filter({ hasText: "进入自选页" })).toHaveAttribute(
      "href",
      "/watchlist"
    );
    await expectVisible(drawer.locator("a").filter({ hasText: "今日体检" })).toHaveAttribute(
      "href",
      "/me?tab=triage"
    );
  });

  test("/watchlist 未登录被守卫送登录页且带 returnTo", async ({ page }) => {
    await page.goto("/watchlist");
    await expect(page).toHaveURL(/\/login\?returnTo=%2Fwatchlist$/);
  });

  test("/watchlist 登录态渲染工作台三件：清单 + 体检卡 + 标签速览", async ({ page }) => {
    await mockAuthedSurface(page);
    await page.goto("/watchlist");
    await expectVisible(page.locator('[data-testid="watchlist-page"]')).toBeVisible();
    // 清单面板（与 /me?tab=watchlist 同一组件，Ruling 31）
    await expectVisible(page.getByText("我的自选（0）")).toBeVisible();
    // 体检入口卡：triage 401 → 「暂不可得」（诚实降级，不是假数字）
    const triageCard = page.locator('[data-testid="watchlist-triage-card"]');
    await expectVisible(triageCard).toBeVisible();
    await expectVisible(triageCard.getByText("体检数据暂不可得")).toBeVisible();
    await expectVisible(triageCard.locator("a").filter({ hasText: "去体检" })).toHaveAttribute(
      "href",
      "/me?tab=triage"
    );
    // 标签速览
    await expectVisible(page.getByText("观察池")).toBeVisible();
  });

  test("UserMenu 有「我的工作台」入口指向 /me", async ({ page }) => {
    await mockAuthedSurface(page);
    await page.goto("/watchlist");
    // 账号菜单是 hover/点击触发的 Dropdown
    await page.locator("header").getByText("树测试").click();
    const item = page.locator(".ant-dropdown-menu-item").filter({ hasText: "我的工作台" });
    await expectVisible(item).toBeVisible();
    await item.click();
    await expect(page).toHaveURL(/\/me$/);
  });

  test("左树三档形态：1280 展开、1080 图标档无弹窗泄漏、768 不渲染且支持手动折叠", async ({ page }) => {
    // 1280（≥1200 xl）：默认展开 216px
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/market");
    const rail = page.locator('[data-testid="module-side-nav"]');
    await expectVisible(rail).toBeVisible();
    await expect.poll(async () => (await rail.boundingBox())?.width ?? 0).toBeGreaterThanOrEqual(200);

    // 992–1199（lg–xl）：64px 图标档，且折叠态不自弹任何子菜单浮层
    await page.setViewportSize({ width: 1080, height: 800 });
    await expectVisible(page.locator('[data-testid="module-side-nav"].ant-menu-inline-collapsed')).toBeVisible();
    await expect.poll(async () => (await rail.boundingBox())?.width ?? 0).toBeLessThanOrEqual(66);
    await expect(page.locator(".ant-menu-submenu-popup:not(.ant-menu-submenu-hidden)")).toHaveCount(0);

    // 手动展开切换按钮生效
    const toggle = page.locator('[data-testid="sidebar-collapse-toggle"]');
    await expectVisible(toggle).toBeVisible();
    await toggle.click();
    await expect.poll(async () => (await rail.boundingBox())?.width ?? 0).toBeGreaterThanOrEqual(200);

    // <992：侧栏卸载，由 MainLayout 统一渲染顶部横向模块胶囊条（无横向溢出）
    await page.setViewportSize({ width: 768, height: 800 });
    await expect(rail).toHaveCount(0);
    await expectVisible(page.locator('[data-testid="module-mobile-nav"]')).toBeVisible();
  });
});
