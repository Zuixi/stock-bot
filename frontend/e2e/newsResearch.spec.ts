import { expect, test } from "@playwright/test";

const MOCK_USER = {
  id: "usr-e2e-news",
  username: "trader_news",
  email: "news@example.com",
  display_name: "研究员",
  status: "active",
  is_superuser: false,
  must_change_password: false,
  roles: ["trader"],
  permissions: ["stocks:read", "watchlists:write"],
  created_at: "2026-09-09T00:00:00Z",
};

const BASE = {
  content_type: "report",
  source_name: "eastmoney_report",
  publisher_tier: "sellside",
  publisher: "华泰证券",
  ingested_at: "2026-11-11T10:00:00+08:00",
  review_status: "auto",
  user_state: null,
  fine_subtype: "broker",
  event_tags: ["评级上调", "含目标价"],
  impact: "high",
  in_watchlist: false,
  entities: [
    { entity_type: "stock", entity_id: "002714" },
    { entity_type: "industry", entity_id: "养殖业" },
  ],
};

const GOOD = {
  ...BASE,
  id: 1,
  title: "牧原股份(002714)三季报点评：成本领先，出栏稳增",
  published_at: "2026-11-11T08:00:00+08:00",
  url: "https://pdf.dfcfw.com/pdf/H3_good_1.pdf",
  effective: true,
  ineffective_reasons: [],
  extracted: { core_view_status: "not_extracted", industry: "养殖业", rating_change: 0 },
  metrics: [
    { metric_key: "rating", period: null, value: null, value_text: "买入", unit: null, source_span: {} },
    { metric_key: "rating_change", period: null, value: 0, value_text: null, unit: null, source_span: {} },
    { metric_key: "target_price", period: null, value: 55.5, value_text: null, unit: "CNY", source_span: {} },
    { metric_key: "eps_forecast", period: "2026E", value: 2.1, value_text: null, unit: "CNY", source_span: {} },
    { metric_key: "eps_forecast", period: "2027E", value: 2.6, value_text: null, unit: "CNY", source_span: {} },
    { metric_key: "pe_forecast", period: "2026E", value: 20.1, value_text: null, unit: "x", source_span: {} },
  ],
};

const FILTERED = {
  ...BASE,
  id: 2,
  title: "某公司(000001)点评：维持评级",
  published_at: "2026-11-10T08:00:00+08:00",
  url: "https://pdf.dfcfw.com/pdf/H3_filtered_1.pdf",
  effective: false,
  ineffective_reasons: ["superseded"],
  extracted: { core_view_status: "not_extracted", industry: "银行", rating_change: 3, superseded_by: 1 },
  metrics: [
    { metric_key: "rating", period: null, value: null, value_text: "增持", unit: null, source_span: {} },
  ],
};

test.describe("/news/research 研究资讯", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/auth/session", (route) => route.fulfill({ status: 200, json: MOCK_USER }));
    await page.route("**/api/v1/content/nav-summary*", (route) =>
      route.fulfill({
        status: 200,
        json: {
          as_of: GOOD.published_at,
          watchlist_hits: 0,
          watchlist_unread: 0,
          processed_count: 0,
          archived_count: 0,
          channels: {},
          sources: [],
          dragon_tiger: { latest_date: null, row_count: 0, watchlist_hits: 0 },
          block_trades: { latest_date: null, row_count: 0, watchlist_hits: 0 },
        },
      })
    );
    await page.route("**/api/v1/content/*/context*", (route) =>
      route.fulfill({ status: 200, json: { item: GOOD, source_spans: [], stock_snapshot: null, related_timeline: [], peer_reports: null } })
    );
    await page.route("**/api/v1/content/feed*", (route) => {
      const include = new URL(route.request().url()).searchParams.get("include_ineffective");
      const items = include === "true" ? [GOOD, FILTERED] : [GOOD];
      return route.fulfill({
        status: 200,
        json: { items, total: items.length, limit: 25, offset: 0, has_more: false, as_of: GOOD.published_at },
      });
    });
  });

  test("默认只显示有效研报，结构化字段与未抽取的核心观点都上屏", async ({ page }) => {
    await page.goto("/news/research", { waitUntil: "domcontentloaded" });

    const rows = page.getByTestId("content-row");
    await expect(rows).toHaveCount(1);

    const row = rows.first();
    await expect(row).toContainText("买入");
    await expect(row).toContainText("上调");
    await expect(row).toContainText("55.50");
    await expect(row).toContainText("2026E");
    await expect(row).toContainText("核心观点未抽取");
    await expect(row.getByTestId("content-original-link")).toHaveAttribute("href", /^https:\/\//);
    await expect(page.getByTestId("research-ineffective-reasons")).toHaveCount(0);
  });

  test("打开「显示被过滤」后出现被过滤行与原因", async ({ page }) => {
    await page.goto("/news/research", { waitUntil: "domcontentloaded" });
    await expect(page.getByTestId("content-row")).toHaveCount(1);

    await page.getByTestId("research-include-ineffective").click();

    await expect(page.getByTestId("content-row")).toHaveCount(2);
    const reasons = page.getByTestId("research-ineffective-reasons");
    await expect(reasons).toBeVisible();
    await expect(reasons).toContainText("重复");
  });
});
