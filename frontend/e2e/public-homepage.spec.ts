import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import {
  TRIPLET_GRID_TEMPLATE,
  TRIPLET_LABEL,
  TRIPLET_ORDER,
  TRIPLET_WIDTH,
} from "../src/shared/ui/instrumentTriplet";

/**
 * 公开行情台首页 E2E。
 *
 * 首页产品决策为「免登录行情为主」：行情区块是主内容，营销区压缩到尾部。
 * 本文件按 Task 递进锁定契约：
 * - 1.4 导航锚点齐全 + 榜单区块骨架挂载
 * - 1.5 脉搏区（指数条 / 涨跌分布柱 / 家数汇总）与 11 桶完整性
 * - 1.6/2.7 榜单四 Tab 与 DeltaText 缺失值 `--` 契约
 * - 3.2 板块区申万一级口径 + CSRC 回退
 */
const MOCK_SESSION_ANON = (page: import("@playwright/test").Page) =>
  page.route("**/auth/session", (route) =>
    route.fulfill({
      status: 401,
      contentType: "application/json",
      body: JSON.stringify({ code: "AUTH_UNAUTHORIZED", message: "未登录或会话已过期" }),
    })
  );

/**
 * 榜单/申万 mock 的载荷来自**真实端点快照**（`fixtures/*.sample.json`，容器内实抓）。
 * backend/tests/test_market_contract.py 锁同一批文件的 key set —— 后端字段改名会
 * 先让后端契约测试转红，mock 不会与后端契约静默漂移。
 */
interface RankingSampleItem {
  symbol: string;
  name: string;
  exchange?: string | null;
  close?: number | null;
  pct_chg?: number | null;
  amount?: number | null;
  volume?: number | null;
  turnover_rate?: number | null;
  total_mv?: number | null;
}

interface RankingSampleResponse {
  as_of: string;
  as_of_quality: string;
  as_of_reason: string | null;
  is_latest_trading_day: boolean;
  type: string;
  items: RankingSampleItem[];
}

const RANKINGS_SAMPLE = JSON.parse(
  readFileSync(new URL("./fixtures/rankings.sample.json", import.meta.url), "utf8"),
) as Record<string, RankingSampleResponse>;

const SW_PERFORMANCE_SAMPLE = JSON.parse(
  readFileSync(new URL("./fixtures/swPerformance.sample.json", import.meta.url), "utf8"),
) as {
  as_of: string;
  as_of_quality: string;
  as_of_reason: string | null;
  items: {
    code: string;
    name: string;
    member_count: number;
    avg_pct_chg: number;
    total_amount: number | null;
    up_count: number;
    down_count: number;
  }[];
};

/**
 * 按 `type` 参数返回对应榜单的真实快照。`transform` 仅用于构造真实端点不可能返回的
 * 缺失值行（`pct_chg IS NOT NULL` 已过滤），value 的 key 形状仍取自快照。
 */
async function mockRankings(
  page: import("@playwright/test").Page,
  transform?: (sample: RankingSampleResponse) => RankingSampleResponse,
) {
  await page.route("**/api/v1/market/rankings*", (route) => {
    const type = new URL(route.request().url()).searchParams.get("type") ?? "gainers";
    const sample = RANKINGS_SAMPLE[type] ?? RANKINGS_SAMPLE.gainers;
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(transform ? transform(sample) : sample),
    });
  });
}

test.describe("公开行情台首页", () => {
  test("首页可匿名访问：返回 200 且 H1 可见", async ({ page }) => {
    await MOCK_SESSION_ANON(page);

    const response = await page.goto("/");
    expect(response?.status()).toBe(200);

    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  });

  test("行情为主：导航锚点齐全且榜单区块骨架就位", async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await page.goto("/");
    for (const id of ["pulse", "rankings", "sectors", "money", "news"]) {
      await expect(page.locator(`nav a[href="#${id}"]`)).toBeVisible();
    }
    // 骨架阶段只断言榜单区块挂载；section-pulse 在 Task 1.5 包裹 SectionCard 后才存在
    await expect(page.getByTestId("section-rankings")).toBeVisible();
  });
});

/** 全 11 桶分布（顺序即后端契约 跌停 → 涨停），用于校验分桶求和完整性 */
const MOCK_DISTRIBUTION_11_ITEMS = [
  { range: "跌停", count: 12 },
  { range: ">-7%", count: 30 },
  { range: "-5~-7%", count: 73 },
  { range: "-3~-5%", count: 336 },
  { range: "-1~-3%", count: 1839 },
  { range: "0~-1%", count: 1357 },
  { range: "0~1%", count: 949 },
  { range: "1~3%", count: 606 },
  { range: "3~5%", count: 174 },
  { range: ">5%", count: 113 },
  { range: "涨停", count: 61 },
];

/**
 * 后端 Task 2 起 `/market/distribution` 返回 `{as_of, as_of_quality, as_of_reason, items}` 信封。
 * mock 必须同形状：旧的裸数组会让前端读到 `undefined`（分布卡静默走空态）。
 */
const MOCK_DISTRIBUTION_11 = {
  as_of: "2026-09-11",
  as_of_quality: "complete",
  as_of_reason: null,
  items: MOCK_DISTRIBUTION_11_ITEMS,
};

/** 空态契约：信封在、`items` 为空（而不是整个响应是 `[]`）。 */
const MOCK_DISTRIBUTION_EMPTY = {
  as_of: null,
  as_of_quality: "partial",
  as_of_reason: null,
  items: [],
};

/** down = 12+30+73+336+1839+1357 = 3647；up（含 0~1%）= 949+606+174+113+61 = 1903 */
const MOCK_DIST_DOWN = 3647;
const MOCK_DIST_UP = 1903;

const MOCK_INDICES_8 = Array.from({ length: 8 }, (_, i) => ({
  ts_code: i === 0 ? "000001.SH" : `MOCK${i}.SH`,
  name: i === 0 ? "上证指数" : `测试指数${i}`,
  market: "CN",
  region: "asia",
  price: 3000 + i,
  change: 1.5,
  pct_change: 0.5,
  spark: [],
  updated_at: "2026-09-11T10:00:00",
  source: "realtime",
}));

test.describe("公开行情台首页 · 脉搏区（Task 1.5）", () => {
  test.beforeEach(async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await page.route("**/api/v1/market/global-indices", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(MOCK_INDICES_8),
      })
    );
    await page.route("**/api/v1/market/distribution", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(MOCK_DISTRIBUTION_11),
      })
    );
  });

  test("脉搏区：指数条 + 涨跌分布柱 + 家数汇总", async ({ page }) => {
    await page.goto("/#pulse");
    const pulse = page.getByTestId("section-pulse");
    await expect(pulse.locator(".index-ticker")).toHaveCount(8, { timeout: 15000 });
    await expect(pulse.locator(".distribution-bars")).toBeVisible();
    // 家数汇总：up 含 0~1%，down 含 0~-1%——两侧对称且穷尽 11 桶
    await expect(pulse.getByText(/上涨\s*1,903/)).toBeVisible();
    await expect(pulse.getByText(/下跌\s*3,647/)).toBeVisible();
  });

  test("涨跌分桶完整：上涨 + 下跌 = 11 桶总和（不丢 0~1% 桶）", async ({ page }) => {
    await page.goto("/#pulse");
    const pulse = page.getByTestId("section-pulse");
    await expect(pulse.locator(".distribution-bars")).toBeVisible({ timeout: 15000 });

    // 柱状图逐桶渲染，家数求和必须等于 11 桶总和
    const counts = await pulse.locator(".distribution-bars__count").allTextContents();
    expect(counts).toHaveLength(11);
    const sum = counts.reduce((s, c) => s + Number(c.replace(/[^\d]/g, "")), 0);

    // 汇总行的上涨/下跌必须与实际分桶一致，且两者之和 == 11 桶总和（漏桶即在此暴露）
    const [upText, downText] = await pulse
      .locator(".landing-pulse-summary b")
      .allTextContents();
    const up = Number(upText.replace(/[^\d]/g, ""));
    const down = Number(downText.replace(/[^\d]/g, ""));
    expect(up).toBe(MOCK_DIST_UP);
    expect(down).toBe(MOCK_DIST_DOWN);
    expect(up + down).toBe(sum);
    expect(sum).toBe(MOCK_DIST_UP + MOCK_DIST_DOWN);
  });

  test("分布 items 为空时走不可用占位，而非 上涨 0 · 下跌 0", async ({ page }) => {
    // 后注册的路由优先，覆盖 beforeEach 的 11 桶 mock
    await page.route("**/api/v1/market/distribution", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(MOCK_DISTRIBUTION_EMPTY),
      })
    );
    await page.goto("/#pulse");
    const pulse = page.getByTestId("section-pulse");
    await expect(pulse.getByText("当日涨跌分布暂不可用")).toBeVisible({ timeout: 15000 });
    await expect(pulse.locator(".distribution-bars")).toHaveCount(0);
    await expect(pulse.locator(".landing-pulse-summary b")).toHaveCount(0);
  });
});

/** 板块（CSRC 口径）信封：Task 2 起 `/market/sectors` 与 `/market/capital-flow` 同款包对象。 */
const MOCK_SECTORS_ITEMS = [
  { name: "船舶", changePercent: 4.46, totalMarketCap: 1.14e10, stockCount: 11, topStocks: [] },
  { name: "水运", changePercent: 3.62, totalMarketCap: 1.36e10, stockCount: 19, topStocks: [] },
  { name: "煤炭开采", changePercent: 3.47, totalMarketCap: 1.45e10, stockCount: 25, topStocks: [] },
  { name: "焦炭加工", changePercent: 3.13, totalMarketCap: 2.31e9, stockCount: 7, topStocks: [] },
  { name: "渔业", changePercent: 2.82, totalMarketCap: 2.58e9, stockCount: 7, topStocks: [] },
  { name: "黄金", changePercent: 2.24, totalMarketCap: 1.7e10, stockCount: 10, topStocks: [] },
  { name: "港口", changePercent: 2.08, totalMarketCap: 3.5e9, stockCount: 16, topStocks: [] },
  { name: "铜", changePercent: 2.01, totalMarketCap: 3.18e10, stockCount: 18, topStocks: [] },
  { name: "水力发电", changePercent: 1.68, totalMarketCap: 5.68e9, stockCount: 20, topStocks: [] },
];

const MOCK_SECTORS = {
  as_of: "2026-09-11",
  as_of_quality: "complete",
  as_of_reason: null,
  items: MOCK_SECTORS_ITEMS,
};

/** 申万一级行业聚合 mock 使用真实端点快照（见文件头 fixtures 说明）。 */
const MOCK_SW_PERFORMANCE = SW_PERFORMANCE_SAMPLE;

const MOCK_CAPITAL_FLOW_ITEMS = [
  { name: "元器件", inflow: 1509.75, outflow: -724.07 },
  { name: "半导体", inflow: 443.88, outflow: -1357.9 },
  { name: "通信设备", inflow: 1140.21, outflow: -569.02 },
  { name: "电气设备", inflow: 691.36, outflow: -405.52 },
  { name: "专用机械", inflow: 498.27, outflow: -473.62 },
  { name: "化工原料", inflow: 502.98, outflow: -246.72 },
  { name: "软件服务", inflow: 105.41, outflow: -437.9 },
  { name: "小金属", inflow: 340.59, outflow: -102.47 },
  { name: "汽车配件", inflow: 164.78, outflow: -243.14 },
];

const MOCK_CAPITAL_FLOW = {
  as_of: "2026-09-11",
  as_of_quality: "complete",
  as_of_reason: null,
  items: MOCK_CAPITAL_FLOW_ITEMS,
};

const MOCK_MONEYFLOW = {
  today: {
    total: {
      amount: 1_647_147_829_484.9,
      main_net: -31_581_126_656,
      super_large_net: -16_085_057_536,
      large_net: -15_496_069_120,
      mid_net: 2_024_771_584,
      small_net: 29_556_350_976,
    },
    markets: [
      { code: "000001", name: "上证指数", main_net: -15_583_944_704, super_large_net: -7_581_204_480, large_net: -8_002_740_224, mid_net: 1_721_257_984, small_net: 13_862_682_624, main_ratio: -2 },
    ],
  },
  history_as_of: "2026-09-11",
  history_stale_days: 0,
  history: [
    { date: "2026-09-10", main_net: -20_000_000_000, super_large_net: -9e9, large_net: -1.1e10, mid_net: 1e9, small_net: 1.9e10, main_ratio: -1.2, close: 3900, pct_change: -0.5, amount: 1.5e12 },
    { date: "2026-09-11", main_net: -31_581_126_656, super_large_net: -1.6e10, large_net: -1.5e10, mid_net: 2e9, small_net: 2.9e10, main_ratio: -2, close: 3951, pct_change: 0.28, amount: 1.6e12 },
  ],
};

const ANNOUNCE_NOW = new Date();
const TWO_HOURS_AGO = new Date(ANNOUNCE_NOW.getTime() - 2 * 3600 * 1000).toISOString();
const THREE_HOURS_AGO = new Date(ANNOUNCE_NOW.getTime() - 3 * 3600 * 1000).toISOString();

const MOCK_ANNOUNCEMENTS = [
  { announcement_id: "a1", sec_code: "600519", sec_name: "贵州茅台", title: "2026 年半年度报告", announce_time: TWO_HOURS_AGO, category: "report", pdf_url: "http://example.com/a1.pdf" },
  { announcement_id: "a2", sec_code: "000001", sec_name: "平安银行", title: "2026 年第三季度报告", announce_time: THREE_HOURS_AGO, category: "report", pdf_url: "http://example.com/a2.pdf" },
  { announcement_id: "a3", sec_code: "300750", sec_name: "宁德时代", title: "关于向特定对象发行股票的公告", announce_time: TWO_HOURS_AGO, category: "event", pdf_url: "http://example.com/a3.pdf" },
  { announcement_id: "a4", sec_code: "601318", sec_name: "中国平安", title: "关于回购股份进展的公告", announce_time: THREE_HOURS_AGO, category: "event", pdf_url: "http://example.com/a4.pdf" },
];

test.describe("公开行情台首页 · 收口（Task 1.10）", () => {
  test("首页不披露任何数据源名称（含页脚）", async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await page.goto("/");
    await expect(page.locator(".landing-footer")).toBeVisible();

    // 数据源构成属竞争资产：公开页不得出现供应商名称
    const body = await page.locator("body").innerText();
    for (const vendor of [
      "TuShare",
      "tushare",
      "东方财富",
      "东财",
      "巨潮",
      "AKShare",
      "统计局",
      "生意社",
      "上海证券交易所",
    ]) {
      expect(body, `首页不应出现数据源「${vendor}」`).not.toContain(vendor);
    }
    expect(body).not.toContain("数据来源");

    // 来源类别文案同样不得出现（"四级来源/来源徽章"已改为可溯源口径）
    expect(body).not.toContain("四级来源");
    expect(body).not.toContain("来源徽章");
    expect(body).not.toContain("来源与频率");
  });

  test("降级文案不再把行业树/行情与注册绑定", async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await page.route("**/api/v1/market/sw-industry/tree", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: "[]" })
    );
    await page.goto("/");
    const fallback = page.locator(".sw-fallback");
    await expect(fallback).toBeVisible({ timeout: 15000 });
    // 免登录即可看行情/行业树——降级文案不得再出现「注册后…查看」
    await expect(fallback).not.toContainText("注册");
    await expect(fallback).toContainText("申万 31 个一级行业");
  });

  test("账号能力区不再宣称注册才解锁全部投研能力", async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await page.goto("/");
    const perks = page.locator(".landing-callout");
    await expect(perks).toBeVisible();
    // 公开档位必须含行情能力；账号档位为邀请制口径（ADR 0010），不挂"注册"
    await expect(perks).toContainText("免登录");
    await expect(perks).not.toContainText("注册");
    await expect(perks).not.toContainText("解锁全部投研能力");
    await expect(perks).not.toContainText("工作台完整能力");
  });

  test("未登录全链路零 401/403（行情数据接口不允许 401，仅会话探测豁免）", async ({ page }) => {
    const denied: { url: string; status: number }[] = [];
    const seen: string[] = [];
    page.on("response", (r) => {
      seen.push(r.url());
      const status = r.status();
      if (status === 401 || status === 403) denied.push({ url: r.url(), status });
    });
    await page.context().clearCookies();
    await page.goto("/");
    await page.waitForLoadState("networkidle");

    // 非白屏：五个行情区块壳全部就位
    for (const id of ["pulse", "rankings", "sectors", "money", "news"]) {
      await expect(page.getByTestId(`section-${id}`)).toBeVisible();
    }

    // 403 一处都不允许（行情接口不设权限门）
    expect(denied.filter((d) => d.status === 403)).toEqual([]);
    // 401 仅允许会话探测 /auth/session；行情数据接口必须匿名可达
    const dataDenied = denied.filter((d) => !/\/auth\/session/.test(d.url));
    expect(dataDenied).toEqual([]);
    // 防假绿：确实发出了行情数据请求（否则空集合会平凡通过）
    expect(seen.some((u) => u.includes("/api/v1/market/"))).toBe(true);
    // 榜单已切到 /market/rankings（首页不再调用 /exchanges，故以新端点做防假绿锚点）
    expect(seen.some((u) => u.includes("/api/v1/market/rankings"))).toBe(true);
  });

  test("单源故障不白屏：行业源挂掉，邻区与右列照常", async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await mockRankings(page);
    // 左列申万源与其 CSRC 回退源同时挂掉（右列资金流仍走真实/独立路由）
    await page.route("**/api/v1/market/sw-industry/performance*", (route) => route.abort());
    await page.route("**/api/v1/market/sectors*", (route) => route.abort());
    await page.goto("/");

    const sectors = page.getByTestId("section-sectors");
    await expect(sectors).toBeVisible();
    // 故障列自身降级
    await expect(sectors.getByText("行业涨跌暂不可用")).toBeVisible({ timeout: 15000 });
    // 同卡右列（资金流）独立存活
    await expect(sectors.getByText(/净流入|净流出/).first()).toBeVisible({ timeout: 15000 });

    // 邻区照常
    await expect(page.getByTestId("section-pulse")).toBeVisible();
    await expect(page.getByTestId("section-money")).toBeVisible();
    await expect(page.getByTestId("section-news")).toBeVisible();
    const rankings = page.getByTestId("section-rankings");
    await expect(rankings).toBeVisible();
    await expect(rankings.locator(".datarow").first()).toBeVisible({ timeout: 15000 });
  });

  test("全行情源故障仍不白屏：区块壳与品牌区可见", async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await page.route("**/api/v1/market/**", (route) => route.abort());
    await page.route("**/api/v1/exchanges/**", (route) => route.abort());
    await page.goto("/");

    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    for (const id of ["pulse", "rankings", "sectors", "money", "news"]) {
      await expect(page.getByTestId(`section-${id}`)).toBeVisible();
    }
  });
});

test.describe("公开行情台首页 · 快讯区（Task 1.9）", () => {
  test.beforeEach(async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await page.route("**/api/v1/market/announcements*", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_ANNOUNCEMENTS) })
    );
  });

  test("快讯区：公告 Tab 可见且有条目", async ({ page }) => {
    await page.goto("/#news");
    const section = page.getByTestId("section-news");
    await expect(section).toBeVisible();
    await expect(section.getByRole("tab", { name: /财报|公告/ }).first()).toBeVisible();
    await expect(section.getByRole("tab", { name: "重大事项" })).toBeVisible();
    // 默认财报页：只呈现 report 条目，带相对时间
    await expect(section.getByText("2026 年半年度报告")).toBeVisible({ timeout: 15000 });
    await expect(section.getByText("2小时前")).toBeVisible();
    // 公告不再署名来源（公开页不披露数据来源）
    await expect(section.getByText("巨潮")).toHaveCount(0);
    await expect(section.getByText("关于向特定对象发行股票的公告")).toHaveCount(0);
  });

  test("快讯区：切到重大事项 Tab 呈现 event 条目", async ({ page }) => {
    await page.goto("/#news");
    const section = page.getByTestId("section-news");
    await section.getByRole("tab", { name: "重大事项" }).click();
    await expect(section.getByText("关于向特定对象发行股票的公告")).toBeVisible({ timeout: 15000 });
    await expect(section.getByText("2026 年半年度报告")).toHaveCount(0);
  });

  test("快讯区降级：接口故障走错误占位，不谎报「暂无公告快讯」", async ({ page }) => {
    // 后注册优先：覆盖 beforeEach 的 200 mock
    await page.route("**/api/v1/market/announcements*", (route) => route.abort());
    await page.goto("/#news");
    const section = page.getByTestId("section-news");
    // 口径诚实：故障与「确实没有公告」是两种语义，不得共用空态文案
    await expect(section.getByText("公告快讯暂不可用，请稍后重试")).toBeVisible({
      timeout: 15000,
    });
    await expect(section.getByText("暂无公告快讯")).toHaveCount(0);
  });
});

test.describe("公开行情台首页 · 资金区（Task 1.8）", () => {
  test.beforeEach(async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await page.route("**/api/v1/market/market-moneyflow", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_MONEYFLOW) })
    );
  });

  test("资金区：大盘资金流卡片可见（无北向卡）", async ({ page }) => {
    await page.goto("/#money");
    const section = page.getByTestId("section-money");
    await expect(section).toBeVisible();
    await expect(section.getByText("大盘资金流", { exact: true })).toBeVisible({ timeout: 15000 });
    await expect(section.getByText("今日主力净流入")).toBeVisible();
    // 资金块与其余四块同为「SectionCard 壳内纯内容」，不得再嵌一层 Card（卡中卡）
    await expect(section.locator(".ant-card")).toHaveCount(0);
    // 北向数据源断流（northbound_daily 无行），资金区不得渲染北向卡或以本地序列替补
    await expect(section.getByText("北向")).toHaveCount(0);
  });

  test("资金区降级：接口挂掉显示占位，不白屏", async ({ page }) => {
    await page.route("**/api/v1/market/market-moneyflow", (route) => route.abort());
    await page.goto("/#money");
    await expect(page.getByTestId("section-money")).toBeVisible();
    // 卡壳仍在、走占位文案，不整区白屏
    await expect(page.getByTestId("section-money").getByText("大盘资金流", { exact: true })).toBeVisible({ timeout: 15000 });
    await expect(page.getByTestId("section-money").getByText("暂无大盘资金流数据（盘后自动更新）")).toBeVisible();
  });
});

test.describe("公开行情台首页 · 板块区（Task 1.7 / 3.2）", () => {
  test.beforeEach(async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await page.route("**/api/v1/market/sw-industry/performance*", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_SW_PERFORMANCE) })
    );
    await page.route("**/api/v1/market/sectors", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_SECTORS) })
    );
    await page.route("**/api/v1/market/capital-flow", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(MOCK_CAPITAL_FLOW) })
    );
  });

  test("板块区：申万一级行业涨跌 + 资金流 + 口径标注", async ({ page }) => {
    await page.goto("/#sectors");
    const section = page.getByTestId("section-sectors");
    await expect(section).toBeVisible();
    // 口径必须显式可见且与实际数据源一致：左列申万一级，右列近似资金流口径
    await expect(section.getByText("行业口径：申万一级")).toBeVisible();
    await expect(section.getByText("近似口径")).toBeVisible();
    // T+1 行业行情必须标注数据截止日（与榜单同款措辞，来自真实快照 as_of=2026-09-09）
    await expect(section.getByText(/数据截至\s*9月9日/)).toBeVisible();
    // 「申万版即将上线」占位文案必须删除
    await expect(section.getByText("申万版即将上线")).toHaveCount(0);
    // 左列申万一级行业（复用 DataRow/DeltaText）：行业名 + 当日有行情成员数 + 成交额 + 涨跌幅
    const coal = section.locator(".datarow", { hasText: "煤炭" });
    await expect(coal).toBeVisible({ timeout: 15000 });
    await expect(coal.locator(".delta")).toHaveText("+3.20%");
    // member_count 是「当日有行情的成员数」，标注必须诚实（非静态成分总数）
    await expect(coal.getByText("当日有行情 35只")).toBeVisible();
    // 成交额：千元 → 元 → 亿元（19192573.42 千元 ≈ 191.93 亿元）
    await expect(coal.locator(".datarow__price")).toContainText("191.93");
    // 涨跌家数比例条：煤炭 涨31 / 跌3
    const bars = section.locator(".breadth-bar");
    await expect(bars).toHaveCount(8);
    const coalBar = section.locator(".sector-flow__industry", { hasText: "煤炭" }).locator(".breadth-bar");
    await expect(coalBar).toBeVisible();
    await expect(coalBar).toHaveAttribute("title", /涨31 · 跌3/);
    // 右列资金流净额（净流入/净流出）
    await expect(section.getByText(/净流入|净流出/).first()).toBeVisible({ timeout: 15000 });
  });

  test("申万请求失败：回退证监会口径，并把标注如实切回证监会", async ({ page }) => {
    // 后注册优先：覆盖 beforeEach 的申万 mock
    await page.route("**/api/v1/market/sw-industry/performance*", (route) => route.abort());
    await page.goto("/#sectors");
    const section = page.getByTestId("section-sectors");
    // 标注必须跟实际展示的数据源一致，绝不静默错标
    await expect(section.getByText("行业口径：证监会")).toBeVisible({ timeout: 15000 });
    await expect(section.getByText("行业口径：申万一级")).toHaveCount(0);
    // 回退到 CSRC 数据（船舶）
    await expect(section.locator(".datarow", { hasText: "船舶" })).toBeVisible({ timeout: 15000 });
    await expect(section.locator(".datarow", { hasText: "船舶" }).locator(".delta")).toHaveText("+4.46%");
    // 右列独立存活
    await expect(section.getByText(/净流入|净流出/).first()).toBeVisible({ timeout: 15000 });
  });

  test("板块区两列独立降级：行业源全挂不牵连资金流列", async ({ page }) => {
    // 后注册优先：申万与其回退源同时挂掉，资金流仍返回
    await page.route("**/api/v1/market/sw-industry/performance*", (route) => route.abort());
    await page.route("**/api/v1/market/sectors", (route) => route.abort());
    await page.goto("/#sectors");
    const section = page.getByTestId("section-sectors");
    await expect(section).toBeVisible();
    await expect(section.getByText("行业涨跌暂不可用")).toBeVisible({ timeout: 15000 });
    // 右列独立存活
    await expect(section.getByText(/净流入|净流出/).first()).toBeVisible({ timeout: 15000 });
  });
});

test.describe("公开行情台首页 · 榜单区（Task 1.6 / 2.7）", () => {
  test.beforeEach(async ({ page }) => {
    await MOCK_SESSION_ANON(page);
    await mockRankings(page);
  });

  test("榜单区：四个 Tab、默认涨幅榜有数据且显示数据截至", async ({ page }) => {
    await page.goto("/#rankings");
    const section = page.getByTestId("section-rankings");
    for (const name of ["涨幅榜", "跌幅榜", "成交额榜", "换手率榜"]) {
      await expect(section.getByRole("tab", { name })).toBeVisible();
    }
    await expect(section.locator(".datarow", { hasText: "N洛轴股份" })).toBeVisible({
      timeout: 15000,
    });
    // as_of 诚实展示（数据截至 2026-09-09，来自真实快照）
    await expect(section.getByText(/数据截至\s*9月9日/)).toBeVisible();

    /**
     * P1-2：**指标三元组契约**（最新价 → 涨跌额 → 涨跌幅，固定列位 + 右对齐 + 等宽数字）。
     *
     * 作用域 = 榜单卡（`section-rankings`）里的 **.datarow** 行：全局 getByText 在首页会
     * 同时命中板块区/其它卡，故一律收进这一张卡、再收进行内。
     *
     * 断言的是**列位与列宽**，不是数值（数值随快照/实盘变；这里 mock 的行恰好
     * `close`/`pct_chg` 有值而 `change` 不在载荷里，中间那格按契约渲染 `--`——
     * 断言不读它，故后端将来补上 `change` 也不用改这条用例）。
     */
    const row = section.locator(".datarow", { hasText: "N洛轴股份" });
    const val = row.locator(".datarow__val");
    // ① 槽位**齐全、同序**（缺一个 / 换顺序 / 缺值不留位 都会让这条红）
    const valSlots = val.locator(":scope > *");
    await expect(
      valSlots,
      "三元组槽位数不等于契约 —— 缺成员或槽位被合并了"
    ).toHaveCount(TRIPLET_ORDER.length);
    for (let i = 0; i < TRIPLET_ORDER.length; i += 1) {
      const cls = (await valSlots.nth(i).getAttribute("class")) ?? "";
      expect(
        cls.split(/\s+/),
        `第 ${i + 1} 个槽位不是 ${TRIPLET_LABEL[TRIPLET_ORDER[i]]}：class="${cls}"`
      ).toContain(`datarow__slot--${TRIPLET_ORDER[i]}`);
      await expect(valSlots.nth(i), `${TRIPLET_LABEL[TRIPLET_ORDER[i]]} 槽位没有右对齐`).toHaveCSS(
        "text-align",
        "right"
      );
    }
    // ② 栅格列宽 = 契约常量（槽位固定列宽是"跨行竖读"的前提：内容宽度排版会在缺值时左右跳）
    await expect(val).toHaveCSS("grid-template-columns", TRIPLET_GRID_TEMPLATE);
    // ③ 跨行竖读：**每一行**的三个槽位，宽度与"距该行右缘的偏移"都与第一行逐项相同
    //    （3 列栅格里每行在各自栅格列，绝对 x 不同，故这里比的是相对行盒的几何）
    const perRow = await section.locator(".datarow").evaluateAll((rows) =>
      rows.map((r) => {
        const rowRect = r.getBoundingClientRect();
        return Array.from(r.querySelectorAll(".datarow__val > *")).map((s) => {
          const rect = s.getBoundingClientRect();
          return {
            w: Math.round(rect.width),
            fromRight: Math.round(rowRect.right - rect.right),
          };
        });
      })
    );
    expect(perRow.length, "榜单没有行，三元组断言会退化成空转").toBeGreaterThan(1);
    for (const [i, slots] of perRow.entries()) {
      expect(slots.map((s) => s.w), `第 ${i + 1} 行的三元组列宽 ≠ 契约`).toEqual(
        TRIPLET_ORDER.map((m) => TRIPLET_WIDTH[m])
      );
      expect(slots.map((s) => s.fromRight), `第 ${i + 1} 行的三元组列位与第 1 行不齐（竖读失败）`).toEqual(
        perRow[0].map((s) => s.fromRight)
      );
    }
    // ④ 正对照：删掉中间成员后，同一个计数断言必须变红 —— 证明上面的 `toHaveCount(3)`
    //    不是写死的常量，而是真的在读 DOM（仓库里克隆卡片做正对照的同款思路）
    await valSlots.nth(1).evaluate((el) => el.remove());
    await expect(
      val.locator(":scope > *"),
      "正对照失败：删掉一个成员后槽位计数没变 —— 上面的计数断言是空转的"
    ).toHaveCount(TRIPLET_ORDER.length - 1);
  });

  test("换手率榜：切 Tab 呈现换手率口径数据", async ({ page }) => {
    await page.goto("/#rankings");
    const section = page.getByTestId("section-rankings");
    await section.getByRole("tab", { name: "换手率榜" }).click();
    await expect(section.locator(".datarow", { hasText: "N洛轴股份" })).toBeVisible({
      timeout: 15000,
    });
  });

  test("缺失涨跌幅/价格渲染 --（不回退 0.00%），前端不再剔除 null 行", async ({ page }) => {
    // Ruling T：/market/rankings SQL 已 pct_chg IS NOT NULL，客户端守卫移除；
    // 契约仅剩「真缺失 → `--`」。真实端点不会返回 null 行（已 ledger），故在快照
    // 基础上注入缺失值以锁定展示契约（key 形状仍来自 fixture）。
    await mockRankings(page, (sample) => ({
      ...sample,
      items: [{ ...sample.items[0], pct_chg: null, close: null }],
    }));
    await page.goto("/#rankings");
    const section = page.getByTestId("section-rankings");
    const nullRow = section.locator(".datarow").first();
    await expect(nullRow).toBeVisible({ timeout: 15000 });
    await expect(nullRow.locator(".delta")).toHaveText("--");
    // 数值槽同样走 `--`，不留空白
    await expect(nullRow.locator(".datarow__price")).toHaveText("--");
    await expect(section.getByText("0.00%")).toHaveCount(0);
  });

  test("接口降级独立：脉搏区两条查询全失败不影响榜单区渲染", async ({ page }) => {
    await page.route("**/api/v1/market/global-indices", (route) => route.abort());
    await page.route("**/api/v1/market/distribution", (route) => route.abort());

    await page.goto("/#rankings");
    await expect(page.getByTestId("section-pulse")).toBeVisible();
    await expect(
      page.getByTestId("section-rankings").locator(".datarow").first()
    ).toBeVisible({ timeout: 15000 });
  });
});
