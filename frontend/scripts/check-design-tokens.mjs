// 设计令牌门禁：涨跌/情绪色对比度 ≥ 4.5 + theme.ts/theme.css 一致性 + 死 CSS 变量 + §8.1 五组断言。
import { readFileSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";
import { parseSource, walk } from "./lib/ast-scan.mjs";
import { createGate, findVarRefs, FRONTEND_ROOT as root, lineOf, stripCssComments, walkFiles } from "./lib/source-scan.mjs";

const css = readFileSync(join(root, "src/app/styles/theme.css"), "utf8");
const themeTsSource = readFileSync(join(root, "src/app/theme.ts"), "utf8");
const { pass, fail, check, ...gate } = createGate();

const blockOf = (src, marker) => {
  const i = src.indexOf(marker);
  if (i === -1) throw new Error(`marker not found: ${marker}`);
  return src.slice(i, src.indexOf("}", i));
};
const blockOrFail = (src, marker, label) => {
  try { return blockOf(src, marker); }
  catch { fail(`${label}：theme.css 找不到 \`${marker}\` 块 —— 该块的全部断言本轮无法执行`); return null; }
};
const varOf = (text, name) => {
  const m = text.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`));
  if (!m) throw new Error(`--${name} not found`);
  return m[1].toLowerCase();
};
const colorOrFail = (text, name, label) => {
  try { return varOf(text, name); }
  catch { fail(`${label}：theme.css 缺少 --${name}（未定义即无法算对比度，按失败记账）`); return null; }
};
const tsSection = (mode) => {
  const i = themeTsSource.indexOf(`${mode}: {`);
  return i === -1 ? null : themeTsSource.slice(i, themeTsSource.indexOf("},", i));
};
const tsColor = (mode, name) => {
  const m = tsSection(mode)?.match(new RegExp(`"?${name}"?:\\s*"(#[0-9a-fA-F]{6})"`));
  if (!m) throw new Error(`THEME_COLORS.${mode}.${name} not found`);
  return m[1].toLowerCase();
};
const tsMagArray = (mode) => {
  const m = tsSection(mode)?.match(/mag:\s*\[([^\]]*)\]/);
  return m ? [...m[1].matchAll(/"?(#[0-9a-fA-F]{6})"?/g)].map((x) => x[1].toLowerCase()) : null;
};
const lum = (hex) => {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};
const contrast = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };

const MODES = [
  { label: "fallback", marker: ":root {", tsMode: "light" },
  { label: "light", marker: '[data-theme="light"]', tsMode: "light" },
  { label: "dark", marker: '[data-theme="dark"]', tsMode: "dark" },
];

for (const { label, marker, tsMode } of MODES) {
  const b = blockOf(css, marker);
  for (const name of ["up", "down", "sent-extreme-cold", "sent-extreme-hot"]) {
    const hex = varOf(b, name);
    for (const surface of ["bg-page", "bg-panel"]) {
      const bg = varOf(b, surface), ratio = contrast(hex, bg);
      const msg = `${label} --${name} ${hex} on ${bg}(${surface}): ${ratio.toFixed(2)}:1`;
      check(ratio >= 4.5, msg, msg);
    }
    const expected = tsColor(tsMode, name);
    if (expected !== hex) fail(`${label} ${name}: theme.ts(${tsMode}).${name}(${expected}) != theme.css(${hex})`);
  }
}

// ── 死变量检查（.ts/.tsx 走 AST，.css 走文本；逐引用判定 fallback）──
const sourceFiles = walkFiles(join(root, "src"), /\.(css|ts|tsx)$/);
const definedVars = new Set(), refs = [];
const collectFromText = (value, rel, line) => {
  for (const m of value.matchAll(/(--[a-zA-Z0-9-]+)\s*:/g)) definedVars.add(m[1]);
  for (const ref of findVarRefs(value)) refs.push({ name: ref.name, hasFallback: ref.hasFallback, rel, line });
};

for (const file of sourceFiles) {
  const rel = file.slice(root.length + 1), raw = readFileSync(file, "utf8");
  if (file.endsWith(".css")) {
    const text = stripCssComments(raw);
    for (const m of text.matchAll(/(--[a-zA-Z0-9-]+)\s*:/g)) definedVars.add(m[1]);
    for (const ref of findVarRefs(text)) refs.push({ name: ref.name, hasFallback: ref.hasFallback, rel, line: lineOf(text, ref.index) });
    continue;
  }
  let sf;
  try { sf = parseSource(file, raw, (msg) => fail(`${msg} —— 该文件已从本门禁视野里消失，必须修好语法才能被校验`)); }
  catch (err) { fail(`${file} 解析失败：${err.message}`); continue; }
  walk(sf, (node) => {
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      if (/^--[a-zA-Z0-9-]+$/.test(node.text)) definedVars.add(node.text);
      collectFromText(node.text, rel, lineOf(raw, node.getStart(sf)));
    } else if (ts.isTemplateExpression(node)) {
      for (const span of [node.head, ...node.templateSpans.map((s) => s.literal)]) collectFromText(span.text, rel, lineOf(raw, span.getStart(sf)));
    }
  });
}

const undefinedRefs = refs.filter((r) => !definedVars.has(r.name) && !r.hasFallback);
const fallbackOnlyRefs = refs.filter((r) => !definedVars.has(r.name) && r.hasFallback);
if (!undefinedRefs.length) {
  pass(`组件引用的 CSS 变量全部已定义（引用 ${new Set(refs.map((r) => r.name)).size} 个名字 / ${refs.length} 处；定义 ${definedVars.size} 个；扫描 ${sourceFiles.length} 个文件 —— .ts/.tsx 走 AST，.css 走文本）`);
} else {
  for (const r of undefinedRefs) fail(`未定义的 CSS 变量 var(${r.name}) 且**该处未提供兜底值** —— 声明会在 computed-value time 失效并静默继承父级颜色：${r.rel}:${r.line}`);
}
if (fallbackOnlyRefs.length) {
  console.log(`  ⚠ ${fallbackOnlyRefs.length} 处引用的变量未在任何文件里声明，但**该处**提供了兜底值（不失败）：`);
  for (const r of fallbackOnlyRefs) console.log(`      var(${r.name}) @ ${r.rel}:${r.line}`);
}

// ── §8.1 五组断言 ──
const MAG_LEVELS = [0, 1, 2, 3, 4];
for (const { label, marker, tsMode } of MODES) {
  const b = blockOrFail(css, marker, `§8.1-1 ${label}`);
  if (b === null) continue;
  const textPrimary = colorOrFail(b, "text-primary", `§8.1-2 ${label}`);
  const tsMag = tsMagArray(tsMode);
  if (tsMag === null) fail(`§8.1-1 theme.ts(${tsMode}) 缺少 \`mag: [\` 数组 —— 量级色阶必须是同一契约的两侧`);
  else if (tsMag.length !== MAG_LEVELS.length) fail(`§8.1-1 theme.ts(${tsMode}).mag 级数 = ${tsMag.length}，契约 5 级（--mag-0..4）`);
  for (const level of MAG_LEVELS) {
    const hex = colorOrFail(b, `mag-${level}`, `§8.1-1 ${label}`);
    if (hex === null) continue;
    if (tsMag?.[level] !== undefined && tsMag[level] !== hex) fail(`§8.1-1 ${label} mag-${level}: theme.ts(${tsMode})(${tsMag[level]}) != theme.css(${hex})`);
    if (textPrimary === null) continue;
    const ratio = contrast(hex, textPrimary);
    const msg = `§8.1-2 ${label} --mag-${level} ${hex} on ${textPrimary}(text-primary): ${ratio.toFixed(2)}:1`;
    check(ratio >= 4.5, msg, msg);
  }
  if (tsMag?.length === MAG_LEVELS.length) pass(`§8.1-1 ${label} --mag-0..4 齐全且与 theme.ts(${tsMode}).mag 逐项一致`);
  for (const name of ["font-ui", "font-num"]) {
    check(new RegExp(`--${name}\\s*:`).test(b), `§8.1-3 ${label} --${name} 已定义`, `§8.1-3 ${label} 缺少 --${name}（字体族/数字族分离是本轮 token 契约）`);
  }
}

check(/fontFamily:\s*[`"']?var\(--font-ui\)/.test(themeTsSource), "§8.1-3 theme.ts 的 token.fontFamily 引用 var(--font-ui)", "§8.1-3 theme.ts 的 token.fontFamily 未引用 var(--font-ui)（AntD 会退回默认字体族）");
check(/@media\s*\(prefers-reduced-motion:\s*reduce\)/.test(css), "§8.1-4 theme.css 定义 @media (prefers-reduced-motion: reduce) 全局降级", "§8.1-4 theme.css 缺少 @media (prefers-reduced-motion: reduce) —— 无限 shimmer / hover 上浮不降级");
check(/:focus-visible\s*\{/.test(stripCssComments(css)), "§8.1-4 theme.css 定义全局 :focus-visible 焦点环", "§8.1-4 theme.css 缺少全局 :focus-visible 焦点环（键盘可达性）");

const numDecls = [];
for (const file of sourceFiles) {
  const rel = file.slice(root.length + 1);
  for (const [idx, line] of readFileSync(file, "utf8").split("\n").entries()) {
    if (/fontVariantNumeric|font-variant-numeric/.test(line)) numDecls.push(`${rel}:${idx + 1}`);
  }
}
check(
  numDecls.length <= 1,
  `§8.1-5 自绘等宽数字声明 = ${numDecls.length} 处（契约 ≤1，只允许 .num 定义处）`,
  `§8.1-5 自绘 fontVariantNumeric/font-variant-numeric = ${numDecls.length} 处，契约 ≤1（应统一走 \`.num\`；违规处：${numDecls.slice(0, 8).join("、")}${numDecls.length > 8 ? " …" : ""}）`
);

if (gate.failed) console.log(`\n设计令牌门禁未通过：${gate.failed} 项不达标`);
process.exit(gate.failed ? 1 : 0);
