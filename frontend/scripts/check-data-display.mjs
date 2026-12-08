#!/usr/bin/env node
// check-data-display — 防止新增页面手写 toFixed 的棘轮门禁（--update 刷新基线）。
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, "..");
const BASELINE = resolve(HERE, "data-display-baseline.json");

const out = execFileSync("grep", ["-rl", "toFixed(", "src/pages", "src/features"], { cwd: ROOT, encoding: "utf8" });
const found = [...new Set(out.split("\n").filter(Boolean))].sort();

if (process.argv.includes("--update")) {
  writeFileSync(BASELINE, JSON.stringify({ allow: found }, null, 2) + "\n");
  console.log(`✔ baseline updated: ${found.length} files`);
  process.exit(0);
}

const allowed = new Set(JSON.parse(readFileSync(BASELINE, "utf8")).allow ?? []);
const added = found.filter((file) => !allowed.has(file));

if (added.length > 0) {
  console.error("✘ 新增了页面手写数字格式化（应走 shared/ui/NumberText · ChangeText）：");
  for (const file of added) console.error(`  - ${file}`);
  console.error("\n修法：改用 shared/ui 原语；确属图表 formatter 等例外，再 --update 基线并评审。");
  process.exit(1);
}

console.log(`✔ data-display ratchet: ${found.length} known / 0 new`);
