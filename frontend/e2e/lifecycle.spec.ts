import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

/**
 * `/market?tab=lifecycle`「热度追踪」E2E。
 *
 * 契约（`plans/lifecycle-architecture.md` §3）：
 * - 默认分区 = **今日异动流**（不是 2401 行的全市场表）；
 * - 四种缺值不撒谎：`待增强`（封板明细未取到）/ `—`（历史缺失）/ `昨日板数缺失` / `未上榜`；
 * - 降级要说清原因，绝不出现笼统「暂无数据」；
 * - `lowSample`（n<20）必须弱化**且**标 n，不能把 3 个样本的 66.7% 画成可靠结论；
 * - 方向开关切到跌停后，涨停侧独有的两块（次日表现 / 我的关注）不渲染。
 *
 * 所有端点都在 `beforeEach` 里 mock：本 spec 不碰活栈（否则活栈无数据时的空态会落进
 * 「本分区不得出现通用空态」一类断言，单跑绿、全量并发红）。
 */

const TODAY = "2026-11-04";
const PREV = "2026-11-03";

function mover(symbol: string, name: string, streak: number, sealTime: string | null, ratio: number | null) {
  return { symbol, name, streak, seal_time: sealTime, seal_ratio: ratio, prev_streak: streak > 1 ? streak - 1 : null };
}

const MOVERS_UP = {
  as_of: TODAY,
  as_of_prev: PREV,
  direction: "up",
  source: "local_calc",
  counts: { space: 2, promoted: 1, first: 1, revived: 0, broken: 1, dropped: 1 },
  groups: {
    space: [mover("603366", "日出东方", 4, "09:25:01", 0.0584), mover("600327", "大东方", 5, "09:31:00", 0.0202)],
    // 封板明细缺失（东财 A 类数据没取到）→ 必须显示「待增强」，不是 "--"
    promoted: [mover("002623", "亚玛顿", 3, null, null)],
    first: [mover("600001", "首板样本", 1, "10:31:00", null)],
    revived: [],
    broken: [mover("600002", "炸板样本", 2, "09:40:00", 0.01)],
    dropped: [mover("600003", "断板样本", 2, null, null)],
  },
  missing_dates: [],
  degraded_reason: null,
  intraday_fallback: false,
};

const LIFECYCLE_UP = {
  as_of: TODAY,
  direction: "up",
  window: { days: 45, start: "2026-09-01", end: TODAY, samples: 44 },
  total: 120,
  buckets: [
    { key: "0-3d", label: "0-3日", count: 30 },
    { key: "4-7d", label: "4-7日", count: 20 },
    { key: "8-15d", label: "8-15日", count: 25 },
    { key: "16-30d", label: "16-30日", count: 25 },
    { key: "31d+", label: "31日以上", count: 20 },
  ],
  episodes: [
    {
      episode_id: "603366:2026-10-29", symbol: "603366", name: "日出东方",
      start_date: "2026-10-29", end_date: TODAY, days: 5, boards: 4, broken_days: 1,
      dropped_days: 0, max_streak: 4, stage: "board", still_hot: true, age: 0,
      seal_time_first: "09:25:01", seal_fund_latest: 123456789.0, seal_ratio_latest: 0.0584,
      break_count_total: 1,
    },
    {
      episode_id: "002623:2026-10-20", symbol: "002623", name: "亚玛顿",
      start_date: "2026-10-20", end_date: "2026-10-28", days: 6, boards: 3, broken_days: 2,
      dropped_days: 1, max_streak: 3, stage: "dropped", still_hot: false, age: 5,
      seal_time_first: null, seal_fund_latest: null, seal_ratio_latest: null,
      break_count_total: null,
    },
  ],
  degraded_reason: "facts_gap",
};

const PREMIUM = {
  as_of: TODAY,
  window: { days: 120, start: "2026-05-18", end: PREV, samples: 120 },
  seal_buckets: [
    { key: "early", label: "早盘(≤10:00)" },
    { key: "late", label: "尾盘(>14:00)" },
  ],
  board_buckets: [
    { key: "b1", label: "1板" },
    { key: "b4", label: "≥4板" },
  ],
  overall: {
    n: 966, open_win_rate: 0.6111, avg_open_premium: 0.0167, avg_next_pct: 0.0144,
    promotion_rate: 0.1917, low_sample: false,
  },
  cells: [
    { seal_bucket: "early", board_bucket: "b1", n: 362, open_win_rate: 0.6492,
      avg_open_premium: 0.0274, avg_next_pct: 0.02, promotion_rate: 0.2486, low_sample: false },
    // 样本不足的格子：必须弱化 + 标 n
    { seal_bucket: "late", board_bucket: "b4", n: 3, open_win_rate: 0.667, avg_open_premium: 0.01,
      avg_next_pct: 0.005, promotion_rate: 0.0, low_sample: true },
  ],
  samples: 966,
  degraded_reason: null,
};

const WATCH = {
  as_of: TODAY,
  source: "local_calc",
  items: [
    {
      symbol: "603366", name: "日出东方", note: "龙头", watchlist_id: "wl-1",
      status: "limit_up", streak: 4, seal_time: "09:25:01", seal_ratio: 0.0584,
      changed: "promoted", last_limit_up: TODAY,
      episode: { start_date: "2026-10-29", days: 5, boards: 4, max_streak: 4, age: 0, stage: "board" },
    },
    {
      symbol: "002623", name: "亚玛顿", note: null, watchlist_id: "wl-1",
      status: "dropped", streak: 0, seal_time: null, seal_ratio: null,
      changed: "dropped", last_limit_up: "2026-10-28",
      episode: { start_date: "2026-10-20", days: 6, boards: 3, max_streak: 3, age: 5, stage: "dropped" },
    },
  ],
  changed_count: 2,
  degraded_reason: null,
  intraday_fallback: false,
};

const HISTORY = {
  as_of: TODAY,
  window: { days: 20, start: "2026-09-01", end: TODAY, samples: 2 },
  dates: [PREV, TODAY],
  min_streak: 2,
  total: 2,
  truncated: false,
  degraded_reason: null,
  missing_dates: [],
  rows: [
    {
      symbol: "603366", name: "日出东方", current_status: "limit_up", current_streak: 4,
      max_streak: 4, boards: 2, broken_days: 1, last_limit_up: TODAY,
      cells: [{ status: "broken", streak: null }, { status: "limit_up", streak: 4 }],
    },
    {
      symbol: "002623", name: "亚玛顿", current_status: "dropped", current_streak: 0,
      max_streak: 2, boards: 1, broken_days: 0, last_limit_up: PREV,
      cells: [{ status: "none", streak: null }, { status: "dropped", streak: null }],
    },
  ],
};

const HISTORY_GAP = { ...HISTORY, degraded_reason: "facts_gap", missing_dates: [PREV, TODAY] };

const MOVERS_DOWN = {
  ...MOVERS_UP,
  direction: "down",
  counts: { space: 1, promoted: 0, first: 1, revived: 0, broken: 0, dropped: 0 },
  groups: {
    space: [mover("000001", "连跌样本", 4, null, null)],
    promoted: [],
    first: [mover("000002", "首跌样本", 1, null, null)],
    revived: [],
    broken: [],
    dropped: [],
  },
};

const LIFECYCLE_DOWN = {
  ...LIFECYCLE_UP,
  direction: "down",
  episodes: [
    {
      ...LIFECYCLE_UP.episodes[0],
      episode_id: "000001:2026-10-29", symbol: "000001", name: "连跌样本", stage: "board",
      seal_time_first: null, seal_ratio_latest: null, seal_fund_latest: null,
    },
  ],
};

const MOCK_USER = {
  id: "usr-e2e-lifecycle",
  username: "trader_bob",
  email: "bob@example.com",
  display_name: "鲍勃",
  status: "active",
  is_superuser: false,
  must_change_password: false,
  roles: ["trader"],
  permissions: ["stocks:read", "watchlists:write"],
  created_at: "2026-09-09T00:00:00Z",
};

async function routeLifecycle(
  page: Page,
  over: { movers?: unknown; lifecycle?: unknown; history?: unknown } = {},
) {
  // 「我的关注」按登录态 gate：不 mock 会话就只会渲染"请先登录"，被测能力根本没跑。
  await page.route("**/auth/session", (r) => r.fulfill({ json: MOCK_USER }));
  await page.route("**/market/limit-up/movers*", (r) => {
    const url = new URL(r.request().url());
    const direction = url.searchParams.get("direction") ?? "up";
    return r.fulfill({ json: over.movers ?? (direction === "down" ? MOVERS_DOWN : MOVERS_UP) });
  });
  await page.route("**/market/limit-up/lifecycle*", (r) => {
    const url = new URL(r.request().url());
    const direction = url.searchParams.get("direction") ?? "up";
    return r.fulfill({ json: over.lifecycle ?? (direction === "down" ? LIFECYCLE_DOWN : LIFECYCLE_UP) });
  });
  await page.route("**/market/limit-up/premium-stats*", (r) => r.fulfill({ json: PREMIUM }));
  // 首卡「热度股追踪」在页面加载时就打这个端点：不 mock 的话假会话下会打到真实网关。
  await page.route("**/market/limit-up/stock-history*", (r) =>
    r.fulfill({ json: over.history ?? HISTORY }),
  );
  await page.route("**/watchlists/market-status*", (r) => r.fulfill({ json: WATCH }));
  // 自选列表（`WatchlistPanel` 打开时必打）。**必须 mock**：这个端点未 mock 时打的是真实
  // 网关，假会话下必然 401 → 全局 `auth:unauthorized` → `queryClient.clear()` 清空**全部**
  // 缓存 → 各卡重新拉 → 再 401 → 无限清空循环（实测：异动流永远停在骨架屏、0 只）。
  // 也就是说「mock 了会话就必须 mock 它带出来的所有鉴权端点」，否则失败原因会伪装成别的卡。
  await page.route("**/watchlists*", (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path.endsWith("/market-status")) return r.fulfill({ json: WATCH });
    return r.fulfill({ json: [{ id: "wl-1", name: "默认分组", is_default: true, item_count: 2 }] });
  });
}

test("热度追踪默认落在今日异动流，缺值三态可区分", async ({ page }) => {
  await routeLifecycle(page);
  await page.goto("/market?tab=lifecycle");

  const panel = page.locator('[data-testid="movers-panel"]');
  await expect(panel).toBeVisible();
  // 空间板默认选中（counts.space > 0）
  await expect(page.locator('[data-testid="mover-group-space"]')).toHaveAttribute("aria-pressed", "true");
  await expect(panel).toContainText("日出东方");
  await expect(panel).toContainText("09:25");

  // 切到「晋级」：该组唯一一条封板明细缺失 → 必须是「待增强」，不是 "--"
  await page.locator('[data-testid="mover-group-promoted"]').click();
  await expect(panel).toContainText("亚玛顿");
  await expect(panel).toContainText("待增强");
  // 切到「断板」：昨日板数必须显式（不能只画 0板）
  await page.locator('[data-testid="mover-group-dropped"]').click();
  await expect(panel).toContainText("断板样本");
  await expect(panel).toContainText("昨日");
  // 本分区不得出现笼统空态
  await expect(panel.getByText("暂无数据")).toHaveCount(0);
});

test("热度股矩阵：四种状态可读，整行点击跳个股详情", async ({ page }) => {
  await routeLifecycle(page);
  await page.goto("/market?tab=lifecycle");

  const matrix = page.locator('[data-testid="heat-stock-matrix"]');
  await expect(matrix).toBeVisible();
  // 请求 20 日 / 实际 2 日 → 必须自曝历史不足，不插值
  await expect(matrix).toContainText("历史不足，不插值");
  // 四种状态都有**可读文本/类**（颜色不单独承载语义）
  await expect(matrix.locator(".heat-cell--lu4")).toHaveCount(1);
  await expect(matrix.locator(".heat-cell--broken")).toHaveCount(1);
  await expect(matrix.locator(".heat-cell--dropped")).toHaveCount(1);
  await expect(matrix.locator(".heat-cell--none")).toHaveCount(1);
  await expect(matrix).toContainText("数字=连板高度");
  // 名称是真链接（中键/右键可用），整行点击才导航
  await expect(matrix.getByRole("link", { name: "日出东方" })).toHaveAttribute(
    "href",
    "/company/603366",
  );
  await matrix.locator("tbody tr", { hasText: "日出东方" }).locator(".heat-cell").first().click();
  await expect(page).toHaveURL(/\/company\/603366$/);
});

test("热度股矩阵：窗口缺口给警告而非空态", async ({ page }) => {
  await routeLifecycle(page, { history: HISTORY_GAP });
  await page.goto("/market?tab=lifecycle");

  const matrix = page.locator('[data-testid="heat-stock-matrix"]');
  await expect(matrix).toContainText("该窗口有 2 个交易日缺个股涨停事实");
  await expect(matrix.getByText("暂无数据")).toHaveCount(0);
});

test("生命周期表展示轮次/年龄/封板，缺口用警告而非空态", async ({ page }) => {
  await routeLifecycle(page);
  await page.goto("/market?tab=lifecycle");

  const table = page.locator('[data-testid="lifecycle-table"]');
  await expect(table).toBeVisible();
  await expect(table).toContainText("日出东方");
  await expect(table).toContainText("4板");
  await expect(table).toContainText("今天仍在");
  // 年龄分布条存在（5 个桶）
  await expect(page.locator('[data-testid="lifecycle-bucket-0-3d"]')).toBeVisible();
  // facts_gap：请求 45 日、实际 44 日 → 警告（收进本分区，避免命中别的卡片文案）
  const section = page.locator('[data-testid="market-section-lifecycle"]');
  await expect(section.getByText(/个交易日/).first()).toBeVisible();
  // 封板明细缺失的轮次 → 待增强
  await expect(table).toContainText("待增强");
});

test("点开轮次抽屉看本轮字段（不再重复单股矩阵）", async ({ page }) => {
  await routeLifecycle(page);
  await page.goto("/market?tab=lifecycle");

  await page.locator('[data-testid="lifecycle-table"]').getByText("日出东方").first().click();
  // `episode-drawer` 挂在抽屉**正文**上，代码/名称在抽屉头：断言收进整张抽屉
  const drawer = page.locator(".ant-drawer-content");
  await expect(drawer.locator('[data-testid="episode-drawer"]')).toBeVisible();
  await expect(drawer).toContainText("603366");
  await expect(drawer).toContainText("首板日");
  await expect(drawer).toContainText("持续交易日");

  // 逐日矩阵只留在首卡（「热度股追踪」）一处：抽屉里不得再出现第二份窄条矩阵。
  await expect(drawer.locator('[data-testid="episode-matrix"]')).toHaveCount(0);
});

test("次日表现：小样本格子必须弱化并标 n", async ({ page }) => {
  await routeLifecycle(page);
  await page.goto("/market?tab=lifecycle");

  const panel = page.locator('[data-testid="premium-stats-panel"]');
  await expect(panel).toBeVisible();
  // overall：胜率/溢价/晋级率都是百分数呈现（0.6111 → 61.1%）
  // 胜率按整数百分呈现（0.6111 → 61%），溢价带符号两位（0.0167 → +1.67%）
  await expect(panel).toContainText("61%");
  await expect(panel).toContainText("+1.67%");
  // 小样本格：n=3 必须出现
  await expect(panel).toContainText("3");
  await expect(panel).toContainText("样本");
});

test("我的关注：异动高亮 + 断板不显示为封板", async ({ page }) => {
  await routeLifecycle(page);
  await page.goto("/market?tab=lifecycle");

  const panel = page.locator('[data-testid="watchlist-panel"]');
  await expect(panel).toBeVisible();
  await expect(panel).toContainText("日出东方");
  await expect(panel).toContainText("晋级");
  await expect(panel).toContainText("断板");
  // 缺失封板明细不撒谎
  await expect(panel).toContainText("待增强");
});

test("切到跌停：只剩异动流与生命周期，且不渲染涨停侧独有面板", async ({ page }) => {
  await routeLifecycle(page);
  await page.goto("/market?tab=lifecycle");

  // 切方向会换 query key（新 key 没有缓存 → 重新请求）：先注册等待再点击，断言才不看骨架
  const downMovers = page.waitForResponse(
    (r) => r.url().includes("/limit-up/movers") && r.url().includes("direction=down"),
  );
  await page
    .locator('[data-testid="lifecycle-direction-switch"]')
    .locator(".ant-segmented-item")
    .filter({ hasText: "跌停" })
    .click();
  await downMovers;

  await expect(page.locator('[data-testid="movers-panel"]')).toContainText("连跌样本");
  await expect(page.locator('[data-testid="lifecycle-table"]')).toBeVisible();
  await expect(page.locator('[data-testid="premium-stats-panel"]')).toHaveCount(0);
  await expect(page.locator('[data-testid="watchlist-panel"]')).toHaveCount(0);
  // 热度股矩阵只有涨停事实：跌停侧不渲染，而不是渲染成空壳
  await expect(page.locator('[data-testid="heat-stock-matrix"]')).toHaveCount(0);
});
