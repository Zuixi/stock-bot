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

const ITEM = {
  id: 1,
  content_type: "announcement",
  source_name: "cninfo",
  publisher_tier: "legal",
  publisher: "西麦食品",
  title: "2026年第三季度报告",
  published_at: "2026-10-30T18:00:00+08:00",
  ingested_at: "2026-10-30T18:05:00+08:00",
  url: "https://example.com/a.pdf",
  extracted: { subtype: "report", sec_name: "西麦食品", sec_code: "002956" },
  review_status: "auto",
  user_state: null,
  fine_subtype: "periodic",
  event_tags: ["三季报", "核心财务已对齐"],
  impact: "high",
  in_watchlist: true,
  entities: [{ entity_type: "stock", entity_id: "002956" }],
  metrics: [
    {
      metric_key: "revenue",
      period: "2026Q3",
      value: 123000000,
      value_text: null,
      unit: "CNY",
      source_span: { kind: "structured", table: "financial_report_versions", quote: "revenue=123000000" },
    },
  ],
  effective: null,
  ineffective_reasons: [],
  extraction_meta: { mode: "structured", ai_enabled: false, slots: { financial_core: "ready" } },
};

const FEED_RESPONSE = {
  items: [ITEM],
  total: 1,
  limit: 25,
  offset: 0,
  has_more: false,
  as_of: ITEM.published_at,
};

const BRIEF_RESPONSE = {
  as_of: ITEM.published_at,
  kpis: {
    watchlist_hits: 1,
    announcement_high_count: 1,
    effective_report_count: 0,
    policy_count: 0,
    flash_count: 0,
    dragon_tiger_count: 0,
    block_trade_count: 0,
  },
  watchlist_items: [ITEM],
  announcement_highlights: [ITEM],
  report_highlights: [],
  policy_highlights: [],
  dragon_tiger_top: [],
  block_trade_top: [],
  sources: [{ source_name: "cninfo", content_type: "announcement", item_count: 1, latest_published_at: ITEM.published_at, latest_ingested_at: ITEM.ingested_at, median_lag_sec: 120 }],
};

test.describe("/news 资讯中心", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/auth/session", (route) => route.fulfill({ status: 200, json: MOCK_USER }));
    await page.route("**/api/v1/content/nav-summary*", (route) =>
      route.fulfill({
        status: 200,
        json: {
          as_of: ITEM.published_at,
          watchlist_hits: 1,
          watchlist_unread: 1,
          processed_count: 0,
          archived_count: 0,
          channels: {},
          sources: BRIEF_RESPONSE.sources,
          dragon_tiger: { latest_date: null, row_count: 0, watchlist_hits: 0 },
          block_trades: { latest_date: null, row_count: 0, watchlist_hits: 0 },
        },
      })
    );
    await page.route("**/api/v1/content/brief*", (route) => route.fulfill({ status: 200, json: BRIEF_RESPONSE }));
    await page.route("**/api/v1/content/1/context*", (route) =>
      route.fulfill({ status: 200, json: { item: ITEM, source_spans: [ITEM.metrics[0].source_span], stock_snapshot: null, related_timeline: [], peer_reports: null } })
    );
    await page.route("**/api/v1/content/feed*", (route) => {
      const ct = new URL(route.request().url()).searchParams.get("content_type");
      if (ct === "policy" || ct === "news") {
        return route.fulfill({ status: 200, json: { items: [], total: 0, limit: 25, offset: 0, has_more: false, as_of: null } });
      }
      return route.fulfill({ status: 200, json: FEED_RESPONSE });
    });
  });

  test("默认落在今日要闻台，并渲染真实内容行与原文链接", async ({ page }) => {
    await page.goto("/news", { waitUntil: "domcontentloaded" });
    await expect(page.getByText("今日要闻台 · 投研资讯中心")).toBeVisible();

    const row = page.getByTestId("content-row").first();
    await expect(row).toBeVisible();
    await expect(row).toContainText("2026年第三季度报告");
    await expect(row).toContainText("西麦食品");

    const link = row.getByTestId("content-original-link");
    await expect(link).toHaveAttribute("href", /^https:\/\//);
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(page.getByText("规划中")).toHaveCount(0);
  });

  test("扁平语义子路由：政策 / 快讯显式空态，且不伪造数据", async ({ page }) => {
    for (const path of ["/news/policy", "/news/flash"] as const) {
      await page.goto(path, { waitUntil: "domcontentloaded" });
      await expect(page.getByTestId("content-row")).toHaveCount(0);
      await expect(page.getByText("规划中")).toHaveCount(0);
    }
  });
});
