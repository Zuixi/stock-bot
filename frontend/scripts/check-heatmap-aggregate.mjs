// S1.5 热力图聚合口径机械校验：面积守恒、计数诚实、阈值口径、drill-down 可逆、预算生效、加权均值。
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const SRC = new URL("../src/features/market/heatmapAggregate.ts", import.meta.url).pathname;
const ESBUILD = new URL("../node_modules/esbuild/lib/main.js", import.meta.url).pathname;
const outDir = mkdtempSync(join(tmpdir(), "heatmap-agg-"));
const outFile = join(outDir, "mod.mjs");

execFileSync(
  process.execPath,
  [
    "-e",
    `const {transformSync}=require(${JSON.stringify(ESBUILD)});const fs=require("fs");` +
      `fs.writeFileSync(process.argv[1],transformSync(fs.readFileSync(process.argv[2],"utf8"),{loader:"ts",format:"esm",target:"es2020"}).code);`,
    outFile,
    SRC,
  ],
  { encoding: "utf8" }
);

function sample(groups, perGroup, seed = 42) {
  let s = seed >>> 0;
  const rnd = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  return Array.from({ length: groups }, (_, g) => ({
    aggKey: `group:G${g}`,
    children: Array.from({ length: perGroup }, (_, i) => ({
      name: `S${g}-${i}`,
      value: Math.round(1e3 + Math.pow(rnd(), 4) * 5e8),
      pct_chg: Math.round((rnd() * 20 - 10) * 100) / 100,
      symbol: `${g}${i}`,
    })),
  }));
}

const checks = [];
const check = (name, fn) => {
  try { fn(); checks.push({ name, ok: true }); }
  catch (e) { checks.push({ name, ok: false, err: String(e?.message ?? e) }); }
};
const assert = (cond, msg) => { if (!cond) throw new Error(msg); };
const approx = (a, b, eps = 1e-6) => Math.abs(a - b) <= eps * Math.max(1, Math.abs(a), Math.abs(b));

const { aggregateWithBudget, areaTotal, rectCount } = await import(outFile);
const flat = [{ aggKey: "all", children: sample(1, 5559)[0].children }];
const grouped = sample(5, 300);
const manyGroups = sample(32, 180);

for (const [label, groups, budget] of [
  ["flat(5559)", flat, { minShare: 1e-4, maxTotal: 1500 }],
  ["grouped(5x300)", grouped, { minShare: 1e-4, maxTotal: 1500 }],
  ["grouped(32x180)", manyGroups, { minShare: 1e-4, maxTotal: 1500 }],
  ["no-budget", grouped, { minShare: 1e-4, maxTotal: 0 }],
]) {
  const out = aggregateWithBudget(groups, new Set(), budget);
  check(`面积守恒 ${label}`, () => {
    const before = groups.reduce((a, g) => a + areaTotal(g.children), 0);
    const after = out.reduce((a, g) => a + areaTotal(g.children), 0);
    assert(approx(before, after), `面积不守恒: ${before} → ${after}`);
  });
  check(`计数诚实 ${label}`, () => {
    const inRows = groups.reduce((a, g) => a + g.children.length, 0);
    let drawn = 0, folded = 0;
    for (const g of out) for (const leaf of g.children) leaf.isAgg ? (folded += leaf.aggCount) : (drawn += 1);
    assert(drawn + folded === inRows, `画出 ${drawn} + 聚合 ${folded} != 输入 ${inRows}`);
  });
  check(`预算生效 ${label}`, () => {
    if (!budget.maxTotal) return;
    const total = rectCount(out);
    assert(total <= budget.maxTotal + groups.length * 24, `矩形数 ${total} 超出预算 ${budget.maxTotal} + 保底溢出`);
  });
}

check("阈值口径 低于 minShare 不单独成块", () => {
  const groups = sample(3, 400, 7);
  const minShare = 0.02;
  const out = aggregateWithBudget(groups, new Set(), { minShare, maxTotal: 0 });
  const viewTotal = groups.reduce((a, g) => a + areaTotal(g.children), 0);
  for (const g of out) {
    for (const leaf of g.children) {
      if (!leaf.isAgg) {
        assert(leaf.value / viewTotal >= minShare - 1e-12, `叶子 ${leaf.name} 占比 ${(leaf.value / viewTotal).toFixed(5)} < ${minShare} 却单独成块`);
      }
    }
  }
});

check("drill-down 展开后该组不再有聚合块", () => {
  const groups = sample(4, 300, 11);
  const first = aggregateWithBudget(groups, new Set(), { minShare: 1e-4, maxTotal: 900 });
  const aggGroup = first.find((g) => g.children.some((c) => c.isAgg));
  assert(aggGroup, "样例数据没有产生任何聚合块，无法验证 drill-down");
  const expanded = aggregateWithBudget(groups, new Set([aggGroup.aggKey]), { minShare: 1e-4, maxTotal: 900 });
  const target = expanded.find((g) => g.aggKey === aggGroup.aggKey);
  assert(target, `展开后找不到组 ${aggGroup.aggKey}`);
  assert(!target.children.some((c) => c.isAgg), "展开的组里仍有聚合块");
  const src = groups.find((g) => g.aggKey === aggGroup.aggKey);
  assert(target.children.length === src.children.length, `展开后应恢复全量 ${src.children.length}，实为 ${target.children.length}`);
});

check("聚合块 pct_chg = 面积加权均值", () => {
  const groups = [{
    aggKey: "all",
    children: [
      { name: "big", value: 1000, pct_chg: 10, symbol: "A" },
      { name: "small1", value: 10, pct_chg: -10, symbol: "B" },
      { name: "small2", value: 10, pct_chg: -10, symbol: "C" },
    ],
  }];
  const agg = aggregateWithBudget(groups, new Set(), { minShare: 0.5, maxTotal: 0 })[0].children.find((c) => c.isAgg);
  assert(agg, "应产生聚合块");
  assert(Math.abs(agg.pct_chg - -10) < 1e-9, `加权均值应为 -10，实为 ${agg.pct_chg}`);
  assert(agg.aggCount === 2, `aggCount 应为 2，实为 ${agg.aggCount}`);
  assert(agg.value === 20, `聚合块面积应为 20，实为 ${agg.value}`);
});

const failed = checks.filter((c) => !c.ok);
for (const c of checks) console.log(`${c.ok ? "PASS" : "FAIL"}  ${c.name}${c.ok ? "" : " — " + c.err}`);
console.log(`\n聚合口径校验：${checks.length - failed.length}/${checks.length} 通过`);
rmSync(outDir, { recursive: true, force: true });
process.exit(failed.length ? 1 : 0);
