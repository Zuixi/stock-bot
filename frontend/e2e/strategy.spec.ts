import { expect, test, type Page } from "@playwright/test";
import type {
  StrategyBacktestResponse,
  StrategyConfig,
  StrategyEvaluateResponse,
  StrategyListResponse,
} from "../src/shared/api/strategy";

const MOCK_USER = {
  id: "usr-e2e-strategy",
  username: "quant_researcher",
  email: "quant@example.com",
  display_name: "策略研究员",
  status: "active",
  is_superuser: false,
  must_change_password: false,
  roles: ["trader"],
  permissions: ["stocks:read", "watchlists:write", "research:read"],
  created_at: "2026-09-09T00:00:00Z",
};

const BASE_CONFIG: StrategyConfig = {
  universe: {
    exclude_st: true,
    exclude_new_days: 180,
    exclude_unlock_days: 30,
    exclude_regulatory: true,
    exclude_bse: false,
    min_avg_amount_yi: 0.8,
    sw_l1_allow: [],
  },
  factors: {
    max_pe_ttm: 30,
    min_roe: 14,
    max_pb: null,
    min_dv_ratio: null,
    min_trend_r2: 0.35,
    require_ma_bullish: false,
    weight_quality: 0.35,
    weight_value: 0.3,
    weight_trend: 0.2,
    weight_liquidity: 0.15,
  },
  regime: {
    cold_max_pos: 0.35,
    warming_max_pos: 0.8,
    neutral_max_pos: 0.7,
    hot_max_pos: 0.6,
    cooling_max_pos: 0.45,
    stop_loss_pct: 10,
    max_single_weight: 0.12,
    max_industry_weight: 0.25,
    max_holdings: 12,
    weighting_mode: "confidence",
  },
};

const MOCK_STRATEGIES: StrategyListResponse = {
  items: [
    {
      id: "tpl-garp-quality",
      name: "GARP 质量成长",
      description: "兼顾 ROE 质量护城河与合理估值区间，叠加五态仓位控制",
      style_tag: "GARP",
      is_template: true,
      base_template_key: "garp_quality",
      config: BASE_CONFIG,
      updated_at: "2026-12-08T15:00:00+08:00",
    },
    {
      id: "tpl-high-dividend",
      name: "高股息红利低波",
      description: "高股息率与低波动红利资产配置",
      style_tag: "红利低波",
      is_template: true,
      base_template_key: "high_dividend",
      config: {
        ...BASE_CONFIG,
        factors: { ...BASE_CONFIG.factors, max_pe_ttm: 18, min_roe: 10, min_dv_ratio: 4.0 },
      },
      updated_at: "2026-12-08T15:00:00+08:00",
    },
  ],
};

const MOCK_EVALUATE: StrategyEvaluateResponse = {
  as_of: "2026-12-08",
  data_available: true,
  missing_reason: null,
  regime: {
    state: "修复",
    available: true,
    duration_days: 7,
    sentiment_pct: 62.5,
    recommended_max_pos_pct: 80,
    allocated_pos_pct: 64,
    as_of: "2026-12-08",
  },
  funnel: [
    { key: "market", label: "全市场标的", count: 5200, ratio_pct: 100, hint: "沪深北全部 A 股" },
    { key: "clean", label: "排雷过滤后", count: 4120, ratio_pct: 79.2, hint: "剔除 ST / 次新 / 监管预警" },
    { key: "liquid", label: "流动性筛选", count: 1980, ratio_pct: 38.1, hint: "日均成交额达标" },
    { key: "factor", label: "因子阈值达标", count: 48, ratio_pct: 0.9, hint: "PE/ROE 与趋势过线" },
    { key: "selected", label: "最终候选持仓", count: 8, ratio_pct: 0.15, hint: "受单票与行业上限约束" },
  ],
  signals: [
    {
      symbol: "600519",
      ts_code: "600519.SH",
      name: "贵州茅台",
      exchange: "SSE",
      sw_l1: "食品饮料",
      action: "buy",
      confidence: "A",
      target_weight_pct: 12.0,
      score: 91.5,
      close: 1580.0,
      change_pct: 1.85,
      pe_ttm: 22.4,
      pb: 7.2,
      roe: 31.5,
      dv_ratio: 3.1,
      trend_r2: 0.62,
      annual_volatility: 19.4,
      reason: "ROE 连续 5 年稳定高于 25%，估值处于近五年 25% 分位",
      invalidation: "若季度批价连续两周跌破 2200 元或触发 10% 止损线则减仓",
      dimensions: [
        { key: "quality", label: "质量", score: 96 },
        { key: "value", label: "估值", score: 84 },
        { key: "trend", label: "趋势", score: 82 },
        { key: "liquidity", label: "流动性", score: 95 },
      ],
      basis: [
        "PIT 财报 2026Q3：ROE 31.5% ≥ 阈值 14%",
        "动态 PE-TTM 22.4x ≤ 上限 30x",
        "20 日日均成交额 42.3 亿元，流动性充裕",
      ],
    },
    {
      symbol: "600036",
      ts_code: "600036.SH",
      name: "招商银行",
      exchange: "SSE",
      sw_l1: "银行",
      action: "hold",
      confidence: "B",
      target_weight_pct: 8.5,
      score: 79.2,
      close: 38.6,
      change_pct: -0.52,
      pe_ttm: 6.8,
      pb: 0.92,
      roe: 15.1,
      dv_ratio: 4.8,
      trend_r2: 0.44,
      annual_volatility: 16.8,
      reason: "股息率与估值提供安全边际，趋势斜率保持温和上行",
      invalidation: "若净息差超预期下行且跌破 60 日均线 8% 则退出",
      dimensions: [
        { key: "quality", label: "质量", score: 80 },
        { key: "value", label: "估值", score: 90 },
        { key: "trend", label: "趋势", score: 70 },
        { key: "liquidity", label: "流动性", score: 88 },
      ],
      basis: [
        "PIT 财报 2026Q3：ROE 15.1% ≥ 阈值 14%",
        "动态 PE-TTM 6.8x ≤ 上限 30x",
      ],
    },
  ],
  industry_exposure: [
    { sw_l1: "食品饮料", weight_pct: 24.0, benchmark_pct: 12.0, active_pct: 12.0, count: 2 },
    { sw_l1: "银行", weight_pct: 16.5, benchmark_pct: 14.0, active_pct: 2.5, count: 2 },
    { sw_l1: "医药生物", weight_pct: 11.0, benchmark_pct: 9.5, active_pct: 1.5, count: 1 },
  ],
  correlation_pairs: [
    {
      symbol_a: "600519",
      name_a: "贵州茅台",
      symbol_b: "000858",
      name_b: "五粮液",
      corr: 0.78,
      warning: true,
    },
    {
      symbol_a: "600519",
      name_a: "贵州茅台",
      symbol_b: "600036",
      name_b: "招商银行",
      corr: 0.34,
      warning: false,
    },
  ],
  portfolio_vol_est_pct: 16.2,
  concentration_hhi: 0.145,
  cash_buffer_pct: 36.0,
};

const MOCK_BACKTEST: StrategyBacktestResponse = {
  as_of: "2026-12-08",
  benchmark: "000300.SH",
  window_from: "2023-12-08",
  window_to: "2026-12-08",
  oos_from: "2025-12-08",
  sample_count: 36,
  insufficient_sample: false,
  missing_reason: null,
  cagr_pct: { oos: 16.4, is_val: 18.2, benchmark: 5.1 },
  alpha_pct: { oos: 8.2, is_val: 9.5, benchmark: 0.0 },
  sharpe: { oos: 1.42, is_val: 1.56, benchmark: 0.45 },
  max_drawdown_pct: { oos: -11.8, is_val: -14.2, benchmark: -18.5 },
  win_rate_pct: { oos: 64.5, is_val: 66.0, benchmark: 50.0 },
  turnover_annual: 2.4,
  equity_curve: [
    { date: "2024-03-29", strategy_nav: 1.0, benchmark_nav: 1.0, drawdown_pct: 0.0, is_oos: false, regime_state: "冰点" },
    { date: "2024-06-28", strategy_nav: 1.08, benchmark_nav: 1.01, drawdown_pct: -2.1, is_oos: false, regime_state: "修复" },
    { date: "2024-09-30", strategy_nav: 1.19, benchmark_nav: 1.09, drawdown_pct: -1.5, is_oos: false, regime_state: "亢奋" },
    { date: "2024-12-31", strategy_nav: 1.24, benchmark_nav: 1.08, drawdown_pct: -4.2, is_oos: false, regime_state: "中性" },
    { date: "2025-06-30", strategy_nav: 1.31, benchmark_nav: 1.11, drawdown_pct: -6.5, is_oos: false, regime_state: "退潮" },
    { date: "2025-12-08", strategy_nav: 1.36, benchmark_nav: 1.12, drawdown_pct: -3.2, is_oos: true, regime_state: "修复" },
    { date: "2026-03-31", strategy_nav: 1.44, benchmark_nav: 1.14, drawdown_pct: -5.4, is_oos: true, regime_state: "修复" },
    { date: "2026-06-30", strategy_nav: 1.49, benchmark_nav: 1.13, drawdown_pct: -11.8, is_oos: true, regime_state: "冰点" },
    { date: "2026-09-30", strategy_nav: 1.56, benchmark_nav: 1.16, drawdown_pct: -2.6, is_oos: true, regime_state: "亢奋" },
    { date: "2026-12-08", strategy_nav: 1.62, benchmark_nav: 1.18, drawdown_pct: 0.0, is_oos: true, regime_state: "修复" },
  ],
  monthly_returns: [
    {
      year: 2024,
      is_oos_year: false,
      months: [1.2, 2.4, -1.1, 3.0, 0.8, -0.5, 2.1, 1.5, 6.2, -1.8, 0.9, 2.1],
      annual_pct: 17.8,
    },
    {
      year: 2025,
      is_oos_year: true,
      months: [0.5, 1.9, -2.3, 1.4, 2.2, 0.0, 1.8, -0.9, 2.5, 1.1, null, 2.8],
      annual_pct: 11.4,
    },
  ],
  plateau: [
    { roe_min: 10, pe_max: 20, sharpe_oos: 0.98, is_current: false },
    { roe_min: 10, pe_max: 30, sharpe_oos: 1.15, is_current: false },
    { roe_min: 10, pe_max: 40, sharpe_oos: 0.84, is_current: false },
    { roe_min: 14, pe_max: 20, sharpe_oos: 1.28, is_current: false },
    { roe_min: 14, pe_max: 30, sharpe_oos: 1.42, is_current: true },
    { roe_min: 14, pe_max: 40, sharpe_oos: 1.19, is_current: false },
    { roe_min: 18, pe_max: 20, sharpe_oos: 1.11, is_current: false },
    { roe_min: 18, pe_max: 30, sharpe_oos: 1.24, is_current: false },
    { roe_min: 18, pe_max: 40, sharpe_oos: 0.92, is_current: false },
  ],
  audit: [
    {
      key: "pit_financials",
      title: "无前视财务数据 (PIT 公告日对齐)",
      passed: true,
      detail: "所有财报指标严格按公告发布日生效，避免使用未来尚未披露的季报数据。",
    },
    {
      key: "survivorship",
      title: "历史成分股与退市样本保留",
      passed: true,
      detail: "回测池包含历史退市及 ST 变更记录，消除幸存者偏差。",
    },
    {
      key: "oos_stability",
      title: "样本外衰减检验",
      passed: false,
      detail: "2026Q2 期间组合换手略高于阈值，建议关注交易摩擦。",
    },
  ],
  cost_note: "双边千分之二佣金印花税 · 滑点 10bps",
};

async function installCommonMocks(page: Page, options?: { failEvaluate?: boolean }) {
  let evaluateCalls = 0;
  let shouldFailEvaluate = options?.failEvaluate ?? false;

  await page.route("**/auth/session", (route) => route.fulfill({ status: 200, json: MOCK_USER }));
  await page.route("**/auth/csrf", (route) =>
    route.fulfill({ status: 200, json: { csrf_token: "e2e-csrf-token" } })
  );
  await page.route("**/api/v1/watchlists/triage*", (route) =>
    route.fulfill({
      status: 200,
      json: { as_of: "2026-12-08", state: "ok", quiet_count: 0, folded: 0, items: [], unavailable: [], disclaimer: "" },
    })
  );
  await page.route("**/api/v1/watchlists/items*", (route) =>
    route.fulfill({
      status: route.request().method() === "POST" ? 201 : 200,
      json:
        route.request().method() === "GET"
          ? []
          : {
              id: "wl-item-1",
              watchlist_id: "wl-default",
              symbol: "600519",
              sort_order: 0,
              created_at: "2026-12-08T09:00:00Z",
              updated_at: "2026-12-08T09:00:00Z",
            },
    })
  );
  await page.route("**/api/v1/watchlists", (route) => route.fulfill({ status: 200, json: [] }));
  await page.route("**/api/v1/strategies", (route) =>
    route.fulfill({ status: 200, json: MOCK_STRATEGIES })
  );
  await page.route("**/api/v1/strategies/evaluate", (route) => {
    evaluateCalls += 1;
    if (shouldFailEvaluate) {
      return route.fulfill({
        status: 500,
        json: { code: "INTERNAL_ERROR", message: "策略评估服务暂时不可用", trace_id: "e2e-eval-500" },
      });
    }
    return route.fulfill({ status: 200, json: MOCK_EVALUATE });
  });
  await page.route("**/api/v1/strategies/backtest", (route) =>
    route.fulfill({ status: 200, json: MOCK_BACKTEST })
  );

  return {
    getEvaluateCalls: () => evaluateCalls,
    setFailEvaluate: (val: boolean) => {
      shouldFailEvaluate = val;
    },
  };
}

test.describe("/strategy 策略引擎工作台", () => {
  test("渲染模板列表、5 节点漏斗、单开手风琴步骤切换及参数改动实时重算", async ({ page }) => {
    const mocks = await installCommonMocks(page);

    await page.goto("/strategy", { waitUntil: "domcontentloaded" });

    const selector = page.getByTestId("strategy-select");
    await expect(selector).toBeVisible();
    await expect(selector).toContainText("GARP 质量成长");

    const funnel = page.getByTestId("strategy-funnel-strip");
    await expect(funnel).toBeVisible();
    await expect(funnel).toContainText("5200");
    await expect(funnel).toContainText("8");

    const step0 = page.getByTestId("strategy-step-0");
    const step1 = page.getByTestId("strategy-step-1");
    const step2 = page.getByTestId("strategy-step-2");
    await expect(step0).toBeVisible();
    await expect(step1).toBeVisible();
    await expect(step2).toBeVisible();

    // Switch single-open accordion from step 01 -> step 02 -> step 03
    const step1Header = step1.locator(".ant-collapse-header");
    await (await step1Header.count() ? step1Header : step1).click();
    await expect(step1.locator(".ant-collapse-content-active")).toBeVisible();
    await expect(step0.locator(".ant-collapse-content-active")).toHaveCount(0);

    const step2Header = step2.locator(".ant-collapse-header");
    await (await step2Header.count() ? step2Header : step2).click();
    await expect(step2.locator(".ant-collapse-content-active")).toBeVisible();
    await expect(step1.locator(".ant-collapse-content-active")).toHaveCount(0);

    // Re-open step 01 and toggle a rule switch/checkbox to verify live re-evaluation
    const step0Header = step0.locator(".ant-collapse-header");
    await (await step0Header.count() ? step0Header : step0).click();
    await expect(step0.locator(".ant-collapse-content-active")).toBeVisible();

    const beforeCalls = mocks.getEvaluateCalls();
    const evalResponse = page.waitForResponse(
      (res) => res.url().includes("/api/v1/strategies/evaluate") && res.request().method() === "POST"
    );
    const toggleControl = step0.getByRole("switch").first();
    if (await toggleControl.count()) {
      await toggleControl.click();
    } else {
      await step0.locator("input[type='checkbox']").first().click();
    }
    await evalResponse;
    expect(mocks.getEvaluateCalls()).toBeGreaterThan(beforeCalls);
  });

  test("切换至「今日调仓」展示五态仓位预算、候选信号表与证据抽屉", async ({ page }) => {
    await installCommonMocks(page);

    await page.goto("/strategy", { waitUntil: "domcontentloaded" });
    await page.getByTestId("strategy-tab-today").click();

    const signalsTable = page.getByTestId("strategy-signals-table");
    await expect(signalsTable).toBeVisible();
    await expect(signalsTable).toContainText("贵州茅台");
    await expect(signalsTable).toContainText("招商银行");

    // Regime budget line visible on today signals tab
    await expect(page.getByText(/修复/).first()).toBeVisible();
    await expect(page.getByText(/80%/).first()).toBeVisible();

    // Click row to open Evidence Drawer showing PIT basis & invalidation
    await signalsTable.getByText("贵州茅台").click();
    const drawer = page.getByTestId("strategy-evidence-drawer");
    await expect(drawer).toBeVisible();
    await expect(drawer).toContainText("PIT 财报 2026Q3：ROE 31.5% ≥ 阈值 14%");
    await expect(drawer).toContainText("若季度批价连续两周跌破 2200 元或触发 10% 止损线则减仓");
  });

  test("切换至「回测与风控」展示 4 项核心 KPI、ECharts 净值曲线及四类诊断面板切换", async ({ page }) => {
    await installCommonMocks(page);

    await page.goto("/strategy", { waitUntil: "domcontentloaded" });
    await page.getByTestId("strategy-tab-report").click();

    const kpis = page.getByTestId("strategy-report-kpis");
    const runBtn = page.getByTestId("strategy-run-backtest").or(page.getByTestId("strategy-run-backtest-btn"));
    await expect(kpis.or(runBtn.first())).toBeVisible();
    if (!(await kpis.isVisible())) {
      await runBtn.first().click();
    }

    await expect(kpis).toBeVisible();
    await expect(kpis).toContainText("+16.4%");
    await expect(kpis).toContainText("-11.8%");
    await expect(kpis).toContainText("1.42");
    await expect(kpis).toContainText("+8.2%");

    // ECharts equity + drawdown chart renders non-zero canvas
    const chartWrap = page.getByTestId("strategy-equity-chart");
    await expect(chartWrap).toBeVisible();
    const canvas = chartWrap.locator("canvas").first();
    await expect(canvas).toBeVisible();
    const box = await canvas.boundingBox();
    expect(box).not.toBeNull();
    expect((box?.width ?? 0) > 100 && (box?.height ?? 0) > 100).toBe(true);

    // Toggle regime background overlay
    await page.getByTestId("strategy-regime-bg-toggle").click();

    // Switch cleanly between the 4 diagnostic panels (one visible at a time)
    const diagTabs = page.getByTestId("strategy-diag-tabs");
    await expect(diagTabs).toBeVisible();

    await expect(page.getByTestId("strategy-diag-monthly")).toBeVisible();
    await expect(page.getByTestId("strategy-diag-monthly")).toContainText("2025");

    await diagTabs.locator("label.ant-segmented-item").filter({ hasText: "参数稳健性" }).click();
    await expect(page.getByTestId("strategy-diag-plateau")).toBeVisible();
    await expect(page.getByTestId("strategy-diag-plateau")).toContainText("★ 1.42");
    await expect(page.getByTestId("strategy-diag-monthly")).toHaveCount(0);

    await diagTabs.locator("label.ant-segmented-item").filter({ hasText: "行业与相关性" }).click();
    const riskPanel = page.getByTestId("strategy-diag-risk");
    await expect(riskPanel).toBeVisible();
    await expect(riskPanel).toContainText("食品饮料");
    await expect(riskPanel).toContainText("高相关预警");
    await expect(riskPanel).toContainText("0.78");
    await expect(page.getByTestId("strategy-diag-plateau")).toHaveCount(0);

    await diagTabs.locator("label.ant-segmented-item").filter({ hasText: "PIT 审计" }).click();
    const auditPanel = page.getByTestId("strategy-diag-audit");
    await expect(auditPanel).toBeVisible();
    await expect(auditPanel).toContainText("无前视财务数据");
    await expect(page.getByTestId("strategy-diag-risk")).toHaveCount(0);
  });

  test("策略评估接口返回 500 时优雅降级并支持点击重试恢复", async ({ page }) => {
    const mocks = await installCommonMocks(page, { failEvaluate: true });

    await page.goto("/strategy", { waitUntil: "domcontentloaded" });

    const retryBtn = page.getByRole("button", { name: /重试/ });
    await expect(retryBtn).toBeVisible();

    mocks.setFailEvaluate(false);
    const recoverResponse = page.waitForResponse(
      (res) => res.url().includes("/api/v1/strategies/evaluate") && res.status() === 200
    );
    await retryBtn.click();
    await recoverResponse;

    await expect(page.getByTestId("strategy-funnel-strip")).toBeVisible();
  });
});
