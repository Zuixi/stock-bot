// S1.5 热力图性能基准：longtask + ECharts setOption 归因 + 分组首屏 + 交互测量（需 vite:3000 + uvicorn:8000）。
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { chromium } from "playwright-core";
import { INSTRUMENT_SCRIPT, collectPageMetrics, resetObservations } from "./lib/heatmap-perf-instrument.mjs";

const args = new Map(process.argv.slice(2).map((a) => {
  const [k, ...rest] = a.replace(/^--/, "").split("=");
  return [k, rest.join("=") || "1"];
}));
const RUNS = Number(args.get("runs") ?? 3);
const BASE = args.get("url") ?? "http://127.0.0.1:3000/market/heatmap";
const DIAG = [args.get("paint") && `paint=${args.get("paint")}`, args.get("min-share") && `min-share=${args.get("min-share")}`].filter(Boolean).join("&");
const PAGE_URL = DIAG ? `${BASE}?${DIAG}` : BASE;
const JSON_OUT = args.get("json") ?? "";
const BACKEND = args.get("backend") ?? "http://127.0.0.1:8000";

const med = (arr) => (arr.length ? [...arr].sort((a, b) => a - b)[Math.floor(arr.length / 2)] : null);
const textOf = (page, id) => page.locator(`[data-testid="${id}"]`).textContent().catch(() => null);
const clickRadio = (page, id, nth) => page.click(`[data-testid="${id}"] .ant-radio-button-wrapper:nth-child(${nth})`);

try {
  const guard = execFileSync(process.execPath, ["scripts/check-heatmap-aggregate.mjs"], { encoding: "utf8" });
  console.log(`[guard] 聚合口径校验通过\n${guard.trim().split("\n").slice(-2).join("\n")}`);
} catch (e) {
  console.error("[guard] 聚合口径校验失败：\n" + String(e.stdout || e.message));
  process.exit(1);
}

const t0 = Date.now();
const payload = await (await fetch(`${BACKEND}/api/v1/market/heatmap/treemap`)).json();
console.log(`[backend] GET treemap: ${Date.now() - t0}ms, count=${payload.count}, json=${JSON.stringify(payload).length}B, units=${payload.mv_unit}/${payload.amount_unit}, as_of=${payload.as_of}(${payload.as_of_quality})`);

const browser = await chromium.launch();

async function openHeatmapContext() {
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
  const page = await ctx.newPage();
  await page.route("**/api/v1/market/heatmap/**", (r) => r.continue({ url: r.request().url().replace(":3000", ":8000") }));
  await page.route("**/auth/session", (r) => r.fulfill({ status: 401, contentType: "application/json", body: '{"code":"AUTH_UNAUTHORIZED"}' }));
  await page.addInitScript(INSTRUMENT_SCRIPT);
  return { ctx, page };
}

async function measureFirstPaint(url) {
  const { ctx, page } = await openHeatmapContext();
  const tStart = Date.now();
  await page.goto(url, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".section-card canvas", { timeout: 30000 });
  const canvas = Date.now() - tStart;
  await page.waitForFunction(() => /\d{3,}/.test(document.querySelector('[data-testid="heatmap-count"]')?.textContent || ""), { timeout: 30000 });
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  const ready = Date.now() - tStart;
  const m = await collectPageMetrics(page);
  const aggNote = await textOf(page, "heatmap-aggregate-note");
  await ctx.close();
  return { canvas, ready, aggNote, ...m };
}

const allRuns = [];
for (let i = 1; i <= RUNS; i++) {
  const run = await measureFirstPaint(PAGE_URL);
  allRuns.push(run);
  console.log(`[run${i}] goto→canvas ${run.canvas}ms, goto→ready ${run.ready}ms, longTasks(${run.longTasks.length})=${JSON.stringify(run.longTasks)}, longest=${run.longest}ms, >50ms=${run.over50}, >100ms=${run.over100}`);
  console.log(`        setOption x${run.setOptionCount} total=${run.setOptionTotalMs}ms each=${JSON.stringify(run.setOptionMs)} leaves=${JSON.stringify(run.setOptionLeaves)} phases=${JSON.stringify(run.phases.map((p) => `${p.name}:${p.ms}ms`))}`);
  console.log(`        aggregate-note: ${JSON.stringify(run.aggNote)}`);
}

const summary = {
  runs: allRuns,
  median: Object.fromEntries(["canvas", "ready", "longest", "over50", "over100", "setOptionCount", "setOptionTotalMs"].map((k) => [k, med(allRuns.map((r) => r[k]))])),
};
console.log(`[median] canvas ${summary.median.canvas}ms; ready ${summary.median.ready}ms; longest task ${summary.median.longest}ms; tasks>50ms ${summary.median.over50}; tasks>100ms ${summary.median.over100}; setOption x${summary.median.setOptionCount} (${summary.median.setOptionTotalMs}ms)`);

async function interaction() {
  const { ctx, page } = await openHeatmapContext();
  await page.goto(PAGE_URL, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".section-card canvas", { timeout: 30000 });
  await page.waitForTimeout(2000);

  const steps = [];
  async function step(name, action, settleMs = 700) {
    await resetObservations(page);
    const t = Date.now();
    await action();
    await page.waitForTimeout(settleMs);
    const elapsed = Date.now() - t;
    const mm = await collectPageMetrics(page);
    steps.push({ name, elapsed, longest: mm.longest, over50: mm.over50, setOptionCount: mm.setOptionCount, setOptionMs: mm.setOptionMs, setOptionLeaves: mm.setOptionLeaves, buildTreeMs: mm.phases.map((p) => p.ms) });
    console.log(`[interact] ${name}: click→settled ${elapsed}ms (含 ${settleMs}ms 等待), longest=${mm.longest}ms, >50ms=${mm.over50}, setOption x${mm.setOptionCount} ${JSON.stringify(mm.setOptionMs)} leaves=${JSON.stringify(mm.setOptionLeaves)} buildTree=${JSON.stringify(mm.phases.map((p) => p.ms))}`);
    return mm;
  }

  await step("切分组 全市场→申万一级", () => clickRadio(page, "heatmap-group-switch", 2));
  await step("切分组 →概念板块", () => clickRadio(page, "heatmap-group-switch", 3));
  await step("切面积 市值→成交额", () => clickRadio(page, "heatmap-area-switch", 2));
  await step("切回 全市场 + 市值", async () => {
    await clickRadio(page, "heatmap-group-switch", 1);
    await clickRadio(page, "heatmap-area-switch", 1);
  });

  const aggNoteBefore = await textOf(page, "heatmap-aggregate-note");
  const tile = await page.evaluate(() => { try { return window.__heatmapFindAggregateTile?.() ?? null; } catch (e) { return { error: String(e) }; } });
  console.log(`[drill] aggregate tile: ${JSON.stringify(tile)}`);
  let drillAfter = null;
  if (!tile || tile.error || !tile.w) {
    console.log("[drill] SKIP: 未能定位聚合块的屏幕矩形（getLayout() 与命中测试坐标系不重合，见报告「已知问题」）");
  } else {
    await page.evaluate(({ x, y, w, h }) => {
      const mark = document.createElement("div");
      mark.style.cssText = `position:fixed;left:${x - w / 2}px;top:${y - h / 2}px;width:${w}px;height:${h}px;border:2px solid magenta;z-index:99999;pointer-events:none`;
      mark.dataset.testid = "aggregate-tile-mark";
      document.body.appendChild(mark);
    }, tile);
    await page.screenshot({ path: "/tmp/heatmap-aggregate-tile-marked.png" });
    const pathBefore = new URL(page.url()).pathname;
    await step("点击聚合块下钻", () => page.mouse.click(tile.x, tile.y));
    const pathAfter = new URL(page.url()).pathname;
    drillAfter = pathAfter !== pathBefore
      ? `SKIP: 坐标点击命中了个股块并跳转到 ${pathAfter}（坐标系不重合，非下钻失败）`
      : await textOf(page, "heatmap-aggregate-note");
  }
  console.log(`[drill] note before: ${JSON.stringify(aggNoteBefore)}`);
  console.log(`[drill] note after drill-down: ${JSON.stringify(drillAfter)}`);
  await step("面积/分组收起后稳定态", async () => {}, 200);

  const legend = await textOf(page, "heatmap-legend");
  const count = await textOf(page, "heatmap-count");
  console.log(`[legend] ${JSON.stringify(legend)} | [count] ${count}`);
  await page.screenshot({ path: "/tmp/heatmap-perf-final.png" });
  await ctx.close();
  return { steps, drillTile: tile, drillNoteBefore: aggNoteBefore, drillNoteAfter: drillAfter, legend, count };
}

const byGroup = [];
for (const g of ["all", "sw_l1", "concept"]) {
  const m = await measureFirstPaint(`${BASE}?group=${g}${DIAG ? `&${DIAG}` : ""}`);
  const out = { group: g, canvas: m.canvas, ready: m.ready, longest: m.longest, over50: m.over50, over100: m.over100, rects: m.setOptionLeaves.at(-1) ?? null, note: m.aggNote };
  console.log(`[first-paint group=${g}] canvas ${out.canvas}ms, ready ${out.ready}ms, longest=${out.longest}ms, >50ms=${out.over50}, >100ms=${out.over100}, rects=${out.rects}, note=${JSON.stringify(out.note)}`);
  byGroup.push(out);
}

const inter = await interaction();
await browser.close();

const result = { diag: DIAG || "production-default", pageUrl: PAGE_URL, ...summary, firstPaintByGroup: byGroup, interaction: inter };
if (JSON_OUT) { writeFileSync(JSON_OUT, JSON.stringify(result, null, 2)); console.log(`[json] wrote ${JSON_OUT}`); }
console.log("[done]");
