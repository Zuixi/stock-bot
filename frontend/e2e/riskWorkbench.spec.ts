import { expect, test, type Page } from "@playwright/test";

const USER = {
  id: "usr-e2e-risk",
  username: "risk_cro",
  email: "risk@example.com",
  display_name: "风控官",
  status: "active",
  is_superuser: false,
  roles: ["trader"],
  permissions: ["stocks:read", "research:read"],
  created_at: "2026-10-01T00:00:00Z",
};

const DASHBOARD_DATA = {
  as_of: "2026-10-16",
  requested_source: "portfolio",
  effective_source: "portfolio",
  window_days: 250,
  sample_days: 240,
  portfolio_meta: {
    id: "pf-1",
    name: "核心进攻组合",
    total_nav: 1000000,
    market_value: 780000,
    cash: 220000,
    position_pct: 78.0,
    peak_nav: 1040000,
    current_drawdown_pct: -3.85,
    recovery_needed_pct: 4.0,
    position_count: 2,
  },
  glidepath: {
    current_tier: "normal",
    current_tier_label: "正常进攻",
    max_position_pct: 95,
    single_cap_pct: 25,
    overweight_pct: 0,
    tiers: [
      { level: "normal", label: "正常进攻", min_dd: 0, max_dd: -5, max_pos_pct: 95, single_cap_pct: 25, atr_mult_override: null, desc: "常规仓位纪律" },
      { level: "warn", label: "警戒收紧", min_dd: -5, max_dd: -8, max_pos_pct: 70, single_cap_pct: 20, atr_mult_override: 2.0, desc: "收紧新开仓" },
      { level: "defense", label: "防御降仓", min_dd: -8, max_dd: -12, max_pos_pct: 45, single_cap_pct: 15, atr_mult_override: 1.5, desc: "强制降仓" },
      { level: "halt", label: "熔断休眠", min_dd: -12, max_dd: -100, max_pos_pct: 20, single_cap_pct: 10, atr_mult_override: 1.0, desc: "禁止新开仓" },
    ],
  },
  kpis: {
    risk_budget_used_pct: 68.5,
    annualized_vol_pct: 16.4,
    vol_budget_pct: 24.0,
    var_95_yuan: -24500,
    var_95_pct: -2.45,
    cvar_95_yuan: -33200,
    cvar_95_pct: -3.32,
    var_99_yuan: -41000,
    var_99_pct: -4.1,
    portfolio_beta: 1.08,
    effective_n: 2.1,
    weighted_dtl_days: 0.4,
    override_count_90d: 1,
    override_cost_90d_yuan: -3800,
    insufficient_history: false,
    missing_reason: null,
  },
  market_regime: {
    state: "neutral",
    since: "2026-10-08",
    streak_days: 7,
    sentiment_pctile: 54.0,
    available: true,
  },
  breaches: [
    {
      id: "br-1",
      rule_key: "single_cap",
      rule_label: "单票仓位超限",
      severity: "crit",
      symbol: "600519.SH",
      name: "贵州茅台",
      detail: "当前权重 45.0% 超过正常档位上限 25.0%",
      suggestion: "建议减仓至 25% 以下",
      trigger_price: 1500.0,
      resolved_action: null,
    },
  ],
  underwater_series: [
    { trade_date: "2026-10-14", nav_index: 1.01, drawdown_pct: -1.5 },
    { trade_date: "2026-10-15", nav_index: 0.99, drawdown_pct: -3.2 },
    { trade_date: "2026-10-16", nav_index: 0.98, drawdown_pct: -3.85 },
  ],
  positions: [
    {
      symbol: "600519.SH",
      name: "贵州茅台",
      exchange: "SH",
      sw_l1: "食品饮料",
      shares: 300,
      cost_price: 1480.0,
      latest_price: 1500.0,
      market_value: 450000,
      pnl_yuan: 6000,
      pnl_pct: 1.35,
      weight_pct: 45.0,
      cap_pct: 25.0,
      atr_20: 28.5,
      atr_pct: 1.9,
      ma20: 1475.0,
      fixed_stop_pct: 8.0,
      atr_multiplier: 2.0,
      fixed_stop_price: 1361.6,
      atr_stop_price: 1443.0,
      tech_stop_price: 1475.0,
      custom_stop_price: null,
      effective_stop_price: 1475.0,
      stop_source: "ma20",
      stop_buffer_pct: 1.67,
      max_stop_loss_yuan: -7500,
      mcr_pct: 58.0,
      beta: 0.92,
      dtl_days: 0.3,
      sample_days: 240,
      red_flags: [{ level: "crit", code: "single_cap", label: "单票超限" }],
    },
    {
      symbol: "300750.SZ",
      name: "宁德时代",
      exchange: "SZ",
      sw_l1: "电力设备",
      shares: 1500,
      cost_price: 210.0,
      latest_price: 220.0,
      market_value: 330000,
      pnl_yuan: 15000,
      pnl_pct: 4.76,
      weight_pct: 33.0,
      cap_pct: 25.0,
      atr_20: 6.2,
      atr_pct: 2.8,
      ma20: 212.0,
      fixed_stop_pct: 8.0,
      atr_multiplier: 2.0,
      fixed_stop_price: 193.2,
      atr_stop_price: 207.6,
      tech_stop_price: 212.0,
      custom_stop_price: null,
      effective_stop_price: 212.0,
      stop_source: "ma20",
      stop_buffer_pct: 3.64,
      max_stop_loss_yuan: -12000,
      mcr_pct: 42.0,
      beta: 1.24,
      dtl_days: 0.5,
      sample_days: 240,
      red_flags: [{ level: "safe", code: "ok", label: "防线正常" }],
    },
  ],
  sector_exposures: [
    { sector: "食品饮料", weight_pct: 45.0, cap_pct: 35.0, breached: true, symbols: ["600519.SH"] },
    { sector: "电力设备", weight_pct: 33.0, cap_pct: 35.0, breached: false, symbols: ["300750.SZ"] },
  ],
  correlation: {
    symbols: ["600519.SH", "300750.SZ"],
    names: ["贵州茅台", "宁德时代"],
    matrix: [
      [1.0, 0.74],
      [0.74, 1.0],
    ],
    high_corr_pairs: [
      { a: "600519.SH", a_name: "贵州茅台", b: "300750.SZ", b_name: "宁德时代", corr: 0.74 },
    ],
    window_days: 250,
  },
  unavailable_notes: [],
};

const EMPTY_DASHBOARD = {
  ...DASHBOARD_DATA,
  effective_source: "empty",
  portfolio_meta: { ...DASHBOARD_DATA.portfolio_meta, id: null, total_nav: 0, market_value: 0, cash: 0, position_count: 0 },
  breaches: [],
  positions: [],
  sector_exposures: [],
  correlation: { symbols: [], names: [], matrix: [], high_corr_pairs: [], window_days: 250 },
};

const WHAT_IF_RES = {
  symbol: "600519.SH",
  name: "贵州茅台",
  latest_price: 1500.0,
  planned_amount_yuan: 50000,
  planned_shares: 33,
  atr_20: 28.5,
  atr_stop_price: 1443.0,
  atr_suggested_amount_yuan: 42000,
  atr_suggested_shares: 28,
  risk_per_share: 57.0,
  planned_risk_yuan: 1881,
  risk_budget_yuan: 10000,
  pre_weight_pct: 45.0,
  post_weight_pct: 47.6,
  single_cap_pct: 25.0,
  sector: "食品饮料",
  pre_sector_pct: 45.0,
  post_sector_pct: 47.6,
  sector_cap_pct: 35.0,
  pre_var_95_yuan: -24500,
  post_var_95_yuan: -26800,
  var_delta_yuan: -2300,
  max_corr_symbol: "300750.SZ",
  max_corr_name: "宁德时代",
  max_corr_value: 0.74,
  verdict: "block",
  checks: [
    { key: "single_cap", label: "单票上限", status: "block", detail: "试算后 47.6% > 上限 25.0%" },
    { key: "sector_cap", label: "行业集中度", status: "block", detail: "食品饮料 47.6% > 35.0%" },
  ],
  missing_reason: null,
};

const STRESS_RES = {
  as_of: "2026-10-16",
  source: "portfolio",
  total_nav: 1000000,
  unavailable_notes: [],
  scenarios: [
    {
      key: "2015_crash",
      name: "2015 杠杆去化急跌",
      description: "基准指数单周急跌 -15%",
      index_shock_pct: -15,
      estimated_pnl_yuan: -162000,
      estimated_pnl_pct: -16.2,
      post_nav: 838000,
      post_drawdown_pct: -19.4,
      post_tier: "halt",
      post_tier_label: "熔断休眠",
      top_impacts: [
        { symbol: "600519.SH", name: "贵州茅台", beta: 0.92, shock_pct: -13.8, pnl_yuan: -62100 },
      ],
    },
    {
      key: "2024_microcap",
      name: "2024 微盘流动性踩踏",
      description: "流动性冲击 -10%",
      index_shock_pct: -10,
      estimated_pnl_yuan: -108000,
      estimated_pnl_pct: -10.8,
      post_nav: 892000,
      post_drawdown_pct: -14.2,
      post_tier: "halt",
      post_tier_label: "熔断休眠",
      top_impacts: [
        { symbol: "300750.SZ", name: "宁德时代", beta: 1.24, shock_pct: -12.4, pnl_yuan: -40920 },
      ],
    },
  ],
};

const SYSTEMIC_RES = {
  as_of: "2026-10-16",
  market_regime: { state: "retreat", label: "退潮防御", since: "2026-10-10", streak_days: 5, available: true },
  sentiment: { percentile: 22.5, state: "偏冷", available: true },
  liquidity: { turnover_yi: 9850, turnover_pctile: 42.0, limit_down_count: 18, limit_up_count: 45, broken_rate: 31.2, available: true },
  black_swan_events: [
    {
      id: "bs-1",
      date: "2026-10-15",
      severity: "warn",
      title: "部分权重股北向资金连续净流出",
      symbol: "600519.SH",
      name: "贵州茅台",
      detail: "近 3 日累计净流出超 12 亿元",
      category: "资金面",
    },
  ],
  recommended_playbook_key: "retreat",
  playbooks: [
    {
      key: "normal",
      title: "常态进攻预案",
      subtitle: "趋势健康 · 正常执行止损",
      trigger_desc: "情绪分位 > 40% 且无重大黑天鹅",
      max_position_pct: 95,
      checklist: [{ id: "c-n1", label: "维持个股三线止损跟踪", action: "每日收盘复核", priority: "low" }],
    },
    {
      key: "retreat",
      title: "退潮防御预案",
      subtitle: "缩量分歧 · 控制总仓位",
      trigger_desc: "情绪退潮或跌停家数升温",
      max_position_pct: 60,
      checklist: [{ id: "c-r1", label: "暂停非主线新开仓", action: "总仓降至 60% 以下", priority: "high" }],
    },
    {
      key: "crisis",
      title: "危机熔断预案",
      subtitle: "流动性踩踏 · 优先保命",
      trigger_desc: "跌停 > 80 家或组合触发熔断线",
      max_position_pct: 20,
      checklist: [{ id: "c-c1", label: "无条件执行硬止损", action: "降仓至 20%", priority: "high" }],
    },
  ],
};

const RULES_RES = {
  max_single_position_pct: 25,
  max_sector_pct: 35,
  dd_warn_pct: 5,
  dd_defense_pct: 8,
  dd_halt_pct: 12,
  default_fixed_stop_pct: 8,
  default_atr_multiplier: 2,
  corr_warn_threshold: 0.7,
  min_dtl_days_warn: 3,
  vol_budget_pct: 24,
  enforce_hard_block: true,
  enable_unlock_alert: true,
  enable_regulatory_alert: true,
};

const AUDIT_RES = {
  window_days: 90,
  override_count_90d: 1,
  executed_count_90d: 2,
  override_cost_90d_yuan: -3800,
  logs: [
    {
      id: "aud-1",
      created_at: "2026-10-12T07:10:00Z",
      rule_key: "single_cap",
      rule_label: "单票仓位超限",
      symbol: "600519.SH",
      name: "贵州茅台",
      action: "override",
      reason: "等待三季报催化",
      trigger_price: 1510.0,
      price_5d: 1490.0,
      price_10d: null,
      impact_5d_yuan: -3800,
      impact_10d_yuan: null,
      override_cost_yuan: -3800,
    },
  ],
};

async function installRiskMocks(page: Page, options?: { emptyPortfolio?: boolean }) {
  await page.route("**/auth/session", (route) => route.fulfill({ status: 200, json: USER }));
  await page.route("**/auth/csrf", (route) => route.fulfill({ status: 200, json: { csrf_token: "e2e-csrf" } }));
  await page.route("**/api/v1/triage/**", (route) => route.fulfill({ status: 200, json: { hits: 0, items: [] } }));

  await page.route("**/api/v1/risk/dashboard**", (route) =>
    route.fulfill({ status: 200, json: options?.emptyPortfolio ? EMPTY_DASHBOARD : DASHBOARD_DATA }),
  );
  await page.route("**/api/v1/risk/portfolio", (route) =>
    route.fulfill({
      status: 200,
      json: { id: "pf-1", name: "核心进攻组合", cash: 220000, peak_nav: 1040000, positions: [] },
    }),
  );
  await page.route("**/api/v1/risk/stress-test**", (route) =>
    route.fulfill({ status: 200, json: STRESS_RES }),
  );
  await page.route("**/api/v1/risk/systemic", (route) =>
    route.fulfill({ status: 200, json: SYSTEMIC_RES }),
  );
  await page.route("**/api/v1/risk/rules", (route) =>
    route.fulfill({ status: 200, json: RULES_RES }),
  );
  await page.route("**/api/v1/risk/audit**", (route) => {
    if (route.request().method() === "POST") {
      return route.fulfill({
        status: 200,
        json: { ...AUDIT_RES.logs[0], id: "aud-new" },
      });
    }
    return route.fulfill({ status: 200, json: AUDIT_RES });
  });
}

test.describe("/risk 風控工作台 E2E", () => {
  test("1. /risk 总览：滑行道、4 CRO KPI、违规队列与人工豁免提交", async ({ page }) => {
    await installRiskMocks(page);

    let auditPostBody: Record<string, unknown> | null = null;
    await page.route("**/api/v1/risk/audit**", async (route) => {
      if (route.request().method() === "POST") {
        auditPostBody = route.request().postDataJSON() as Record<string, unknown>;
        return route.fulfill({ status: 200, json: { ...AUDIT_RES.logs[0], id: "aud-2" } });
      }
      return route.fulfill({ status: 200, json: AUDIT_RES });
    });

    await page.goto("/risk");
    await expect(page.getByText("四级回撤滑行道（Drawdown Glidepath）")).toBeVisible();
    await expect(page.getByText("风险预算使用率")).toBeVisible();
    await expect(page.getByText("单票仓位超限")).toBeVisible();

    await page.getByRole("button", { name: "人工豁免" }).click();
    await expect(page.getByText("人工豁免确认 · 单票仓位超限")).toBeVisible();
    await page.getByPlaceholder("请输入豁免理由").fill("等待季报窗口确认");
    await page.getByRole("button", { name: "确认豁免并留痕" }).click();

    await expect.poll(() => auditPostBody).not.toBeNull();
    expect(auditPostBody?.["action"]).toBe("override");
    expect(auditPostBody?.["reason"]).toBe("等待季报窗口确认");
  });

  test("2. /risk/positions：持仓防线表、点击行展示三线标尺并保存 PATCH", async ({ page }) => {
    await installRiskMocks(page);

    let patchCalledUrl = "";
    await page.route("**/api/v1/risk/positions/*", async (route) => {
      if (route.request().method() === "PATCH") {
        patchCalledUrl = route.request().url();
        return route.fulfill({ status: 200, json: DASHBOARD_DATA.positions[1] });
      }
      return route.fulfill({ status: 200, json: {} });
    });

    await page.goto("/risk/positions");
    await expect(page.getByText("个股防线台账（点击任意行调出止损标尺）")).toBeVisible();
    await page.getByText("宁德时代").first().click();
    await expect(page.getByText(/三线合一止损标尺.*300750\.SZ/)).toBeVisible();

    await page.getByRole("button", { name: /保存止损参数/ }).click();
    await expect.poll(() => patchCalledUrl).toContain("/api/v1/risk/positions/300750.SZ");
  });

  test("3. /risk/portfolio：What-If 试算、行业暴露、相关性热力图与压力测试切换", async ({ page }) => {
    await installRiskMocks(page);

    let whatIfCalled = false;
    await page.route("**/api/v1/risk/what-if", async (route) => {
      whatIfCalled = true;
      return route.fulfill({ status: 200, json: WHAT_IF_RES });
    });

    await page.goto("/risk/portfolio");
    await expect(page.getByText("申万一级行业集中度 vs 上限")).toBeVisible();
    await expect(page.getByText("持仓相关性热力矩阵 (250D)")).toBeVisible();
    await expect(page.getByText("情景压力测试（Stress Testing）")).toBeVisible();

    await page.getByRole("button", { name: /运行事前风控试算/ }).click();
    await expect.poll(() => whatIfCalled).toBe(true);
    await expect(page.getByText("硬拦截")).toBeVisible();
    await expect(page.getByRole("button", { name: /采纳 ATR 建议仓位/ })).toBeVisible();

    await page.getByRole("button", { name: /2024 微盘流动性踩踏/ }).click();
    await expect(page.getByText("流动性冲击 -10%")).toBeVisible();
  });

  test("4. /risk/systemic：4 张系统性风险雷达卡与应急预案清单", async ({ page }) => {
    await installRiskMocks(page);
    await page.goto("/risk/systemic");

    await expect(page.getByText("市场状态机")).toBeVisible();
    await expect(page.getByText("市场情绪分位")).toBeVisible();
    await expect(page.getByText("全市场流动性与跌停")).toBeVisible();
    await expect(page.getByText("黑天鹅与异动扫描")).toBeVisible();
    await expect(page.getByText("暂停非主线新开仓")).toBeVisible();
  });

  test("5. /risk/rules：规则配置保存 PUT 与违纪成本审计台账", async ({ page }) => {
    await installRiskMocks(page);

    let putRulesCalled = false;
    await page.route("**/api/v1/risk/rules", async (route) => {
      if (route.request().method() === "PUT") {
        putRulesCalled = true;
        return route.fulfill({ status: 200, json: RULES_RES });
      }
      return route.fulfill({ status: 200, json: RULES_RES });
    });

    await page.goto("/risk/rules");
    await expect(page.getByText("风控规则引擎参数配置")).toBeVisible();
    await expect(page.getByText("等待三季报催化")).toBeVisible();

    await page.getByRole("button", { name: /保存规则配置/ }).click();
    await expect.poll(() => putRulesCalled).toBe(true);
  });

  test("6. 空持仓状态：展示引导 CTA 与「从自选股一键镜像导入」", async ({ page }) => {
    await installRiskMocks(page, { emptyPortfolio: true });
    await page.goto("/risk");

    await expect(page.getByText("尚未配置风控持仓台账")).toBeVisible();
    await expect(page.getByRole("button", { name: /从自选股一键镜像导入/ })).toBeVisible();
  });
});
