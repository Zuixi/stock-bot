// 前端字段 ⊆ 后端 schema 契约门禁（P0-6）：StockRecord 声明的每个字段都必须在 StockOut ∪ StockEnrichedOut 中找到。
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createGate, FRONTEND_ROOT as root } from "./lib/source-scan.mjs";

const SCHEMA_PY = join(root, "..", "backend/app/schemas/stock.py");
const TYPES_TS = join(root, "src/shared/types/index.ts");
const API_TS = join(root, "src/shared/api/stocks.ts");
const PLAN_REF = "plans/2026-10-19-stock-detail-overhaul.md P0-6";

const { pass, fail, check, ...gate } = createGate();
const bailIfFailed = () => { if (gate.failed) { console.log(`\n字段契约门禁未通过：${gate.failed} 项`); process.exit(1); } };
const readOrFail = (p) => { try { return readFileSync(p, "utf8"); } catch (e) { fail(`读不到 ${p}（${e.message}）—— 字段契约门禁无法执行`); return null; } };

const ALLOWED_MISSING = new Map([]);
const IRREGULAR_MAPPINGS = {
  industry: { backend: "csrc_desc", reason: "前端 industry 取后端 csrc_desc（名录里的行业描述）；后端同名字段 industry 是另一口径，勿混" },
  turnover: { backend: "amount", reason: "前端 turnover 是**成交额**（元，由后端 amount 千元 ×1e3 换算），换手率另有 turnoverRate" },
  marketCap: { backend: "total_mv", reason: "前端 marketCap ↔ 后端 TuShare 口径 total_mv（万元，mapper 换算为元）" },
  circulatingCap: { backend: "circ_mv", reason: "前端 circulatingCap ↔ 后端 TuShare 口径 circ_mv（万元，mapper 换算为元）" },
  pe: { backend: "pe_ttm", reason: "前端短名 pe 实为滚动市盈率 pe_ttm，后端无裸 pe 字段（`pe`/`pe_ttm` 都查过，绝非漏映射）" },
};

const camelToSnake = (s) => s.replace(/([a-z0-9])([A-Z])/g, "$1_$2").replace(/([A-Z]+)([A-Z][a-z])/g, "$1_$2").toLowerCase();
const countOf = (text, token) => text.split(token).length - 1;
function matchBrace(text, open) {
  let depth = 0;
  for (let i = open; i < text.length; i += 1) {
    if (text[i] === "{") depth += 1;
    else if (text[i] === "}" && --depth === 0) return i;
  }
  return -1;
}

function parsePydanticModels(source) {
  const lines = source.split("\n"), models = new Map();
  for (let i = 0; i < lines.length; i += 1) {
    const head = lines[i].match(/^class\s+([A-Za-z_]\w*)\s*(?:\(([^)]*)\))?\s*:/);
    if (!head) continue;
    const bases = (head[2] ?? "").split(",").map((b) => b.trim().split(".").pop().trim()).filter(Boolean);
    const fields = [];
    let inDoc = false, defDepth = 0;
    for (let j = i + 1; j < lines.length; j += 1) {
      const line = lines[j], trimmed = line.trim();
      if (trimmed !== "" && !/^\s/.test(line)) break;
      if (defDepth > 0) { defDepth = Math.max(0, defDepth + countOf(line, "(") - countOf(line, ")")); continue; }
      if (!trimmed) continue;
      if (inDoc) { if (countOf(line, '"""') % 2 === 1 || countOf(line, "'''") % 2 === 1) inDoc = false; continue; }
      if (/^(#|@|class\s|model_config\b)/.test(trimmed)) continue;
      if (countOf(line, '"""') % 2 === 1 && !/^""".*"""$/.test(trimmed)) { inDoc = true; continue; }
      if (/^("""|''')/.test(trimmed)) continue;
      if (/^(async\s+)?def\s/.test(trimmed)) { defDepth = Math.max(0, countOf(line, "(") - countOf(line, ")")); continue; }
      const field = trimmed.match(/^([a-z_][A-Za-z0-9_]*)\s*:\s*\S/);
      if (field) fields.push(field[1]);
      else if (countOf(line, '"""') % 2 === 1) inDoc = true;
    }
    models.set(head[1], { bases, fields });
  }
  return models;
}

function collectFields(models, name, seen = new Set()) {
  if (seen.has(name)) return [];
  seen.add(name);
  const model = models.get(name);
  return model ? [...model.bases.flatMap((b) => collectFields(models, b, seen)), ...model.fields] : [];
}

function parseInterface(source, name) {
  const head = source.match(new RegExp(`(?:export\\s+)?interface\\s+${name}\\s*(?:extends\\s+([^{]*?))?\\s*\\{`));
  if (!head) return null;
  const open = head.index + head[0].length - 1, close = matchBrace(source, open);
  if (close === -1) return null;
  const bases = (head[1] ?? "").split(",").map((b) => b.replace(/<[^>]*>/g, "").trim().split(".").pop().trim()).filter(Boolean);
  const body = source.slice(open + 1, close).replace(/\/\*[\s\S]*?\*\//g, " ").replace(/\/\/[^\n]*/g, "");
  const pieces = [];
  let pending = "";
  for (const raw of body.split(/[;\n]/)) {
    const piece = raw.trim();
    if (!piece) continue;
    const joined = pending ? `${pending} ${piece}` : piece;
    if (/(?:[?:]|[|&,<(])$/.test(joined)) { pending = joined; continue; }
    pieces.push(joined);
    pending = "";
  }
  if (pending) pieces.push(pending);
  const fields = [], bad = [];
  for (const text of pieces) {
    const m = text.match(/^([A-Za-z_$][\w$]*)\s*\??\s*:\s*\S/);
    if (m) { fields.push(m[1]); continue; }
    const loose = text.replace(/\b(readonly|static|declare|public|private|protected)\b/g, " ").trim().match(/^["']?([A-Za-z_$][\w$]*)["']?\s*\??\s*:/);
    bad.push({ text, name: loose ? loose[1] : null });
  }
  return { bases, fields, bad };
}

function parseStockRecord(source) {
  if (!parseInterface(source, "StockRecord")) return null;
  const fields = [], bad = [], unresolved = [], seen = new Set();
  const walk = (name) => {
    if (seen.has(name)) return;
    seen.add(name);
    const iface = parseInterface(source, name);
    if (!iface) { unresolved.push(name); return; }
    for (const base of iface.bases) walk(base);
    fields.push(...iface.fields);
    bad.push(...iface.bad.map((b) => ({ ...b, from: name })));
  };
  walk("StockRecord");
  return { fields, bad, unresolved };
}

function parseMapperPairs(source, fnName) {
  const head = source.match(new RegExp(`function\\s+${fnName}\\s*\\(`));
  if (!head) return null;
  const open = source.indexOf("{", head.index), close = open === -1 ? -1 : matchBrace(source, open);
  if (close === -1) return null;
  const pairs = new Map(), orphans = [];
  for (const rawLine of source.slice(open + 1, close).split("\n")) {
    const line = rawLine.replace(/\s*\/\/.*$/, "");
    const idents = [...new Set([...line.matchAll(/\bitem\.([A-Za-z_]\w*)/g)].map((m) => m[1]))];
    const m = line.match(/^\s*([A-Za-z_$][\w$]*)\s*:\s*(.+)$/);
    let consumed = null;
    if (m) {
      const backend = m[2].replace(/,\s*$/, "").match(/\bitem\.([A-Za-z_]\w*)/);
      if (backend) { pairs.set(m[1], backend[1]); consumed = backend[1]; }
    }
    if (!idents.length) continue;
    const leftover = consumed ? idents.filter((i) => i !== consumed) : idents;
    if (leftover.length) orphans.push({ fnName, line: rawLine.trim(), idents: leftover });
  }
  return { pairs, orphans };
}

const schemaSource = readOrFail(SCHEMA_PY), typesSource = readOrFail(TYPES_TS), apiSource = readOrFail(API_TS);
bailIfFailed();

const models = parsePydanticModels(schemaSource);
const requiredModels = ["StockOut", "StockEnrichedOut"];
const missingModels = requiredModels.filter((m) => !models.has(m));
if (missingModels.length) fail(`后端 ${SCHEMA_PY} 里找不到模型：${missingModels.join("、")} —— 请同步本脚本与真实 schema`);
for (const m of requiredModels) if (models.has(m) && !models.get(m).fields.length) fail(`解析 ${m} 得到 0 个字段 —— 解析器与真实 schema 形态不符（不许静默当空集）`);
bailIfFailed();

const stockOutFields = collectFields(models, "StockOut");
const enrichedAllFields = collectFields(models, "StockEnrichedOut");
const backendFields = new Set([...stockOutFields, ...enrichedAllFields]);
if (enrichedAllFields.length <= stockOutFields.length) {
  fail(`StockEnrichedOut 未并进继承字段（StockOut ${stockOutFields.length} 个 / StockEnrichedOut 含继承共 ${enrichedAllFields.length} 个）—— 继承链断了，检查 class 声明`);
}
pass(`后端字段集：StockOut ${stockOutFields.length} + StockEnrichedOut 自有 ${models.get("StockEnrichedOut").fields.length}（含继承共 ${enrichedAllFields.length}，去重 ${backendFields.size}）`);
pass(`StockEnrichedOut 继承 StockOut 的字段已并入后端字段集（继承链 ${models.get("StockEnrichedOut").bases.join(" → ")}）`);

const record = parseStockRecord(typesSource);
if (!record) fail(`解析不到 ${TYPES_TS} 的 \`export interface StockRecord { ... }\` —— 请同步本脚本与类型声明`);
else {
  for (const b of record.bad) fail(`无法解析 ${b.from} 的声明「${b.text}」${b.name ? `（疑似字段 ${b.name}）` : ""} — 门禁拒绝静默跳过：改成受支持的 \`name?: type\` 形态，或在 check-api-fields.mjs 里显式支持它`);
  if (record.unresolved.length) fail(`${record.unresolved.join("、")} 解析不到 —— StockRecord 的 extends 继承字段无法核对 （基接口须与本接口同文件声明，或扩展本脚本显式处理；禁止当作"没有字段"跳过）`);
  if (!record.fields.length) fail("解析 StockRecord 得到 0 个字段 —— 解析器与真实类型声明形态不符（不许静默当空集）");
}
bailIfFailed();

const recordFields = record.fields;
const baseMap = parseMapperPairs(apiSource, "mapBackendStock");
const enrichedMap = parseMapperPairs(apiSource, "mapBackendStockEnriched");
if (!baseMap?.pairs.size || !enrichedMap?.pairs.size) {
  fail("mapper 解析失败：`mapBackendStock` / `mapBackendStockEnriched` 里抽不到任何 `前端字段: item.<后端字段>` —— 字段映射的权威来源不可读，门禁无法判定（保持单行映射写法，勿静默降级）");
  bailIfFailed();
}
const mapperPairs = new Map([...baseMap.pairs, ...enrichedMap.pairs]);
pass(`映射来源 = src/shared/api/stocks.ts（mapBackendStock ${baseMap.pairs.size} 条 + mapBackendStockEnriched ${enrichedMap.pairs.size} 条，合并 ${mapperPairs.size} 条）`);

const orphans = [...baseMap.orphans, ...enrichedMap.orphans];
if (!orphans.length) pass(`mapper 的每个 item.<后端字段> 都解析成了映射（无静默漏解析：${baseMap.pairs.size + enrichedMap.pairs.size} 处）`);
else for (const o of orphans) fail(`mapper ${o.fnName} 有 item.<字段> 没被解析成字段映射：${o.idents.join("、")}（行：${o.line}） — 跨行/多字段写法会让脚本退回 camelCase 兜底而假绿，禁止静默跳过`);

const actualIrregular = [...mapperPairs].filter(([f, b]) => b !== camelToSnake(f));
const undocumented = actualIrregular.filter(([f]) => !IRREGULAR_MAPPINGS[f]);
check(!undocumented.length, `mapper 的 ${actualIrregular.length} 条非 camelCase 映射全部有理由（IRREGULAR_MAPPINGS）`, `mapper 里有非 camelCase 映射但没写理由：${undocumented.map(([f, b]) => `${f}→${b}`).join("、")} —— 在 check-api-fields.mjs 的 IRREGULAR_MAPPINGS 补一行理由`);
const staleDocs = Object.entries(IRREGULAR_MAPPINGS).filter(([f, d]) => mapperPairs.get(f) !== d.backend);
check(!staleDocs.length, "IRREGULAR_MAPPINGS 与真实 mapper 逐条一致（无过期理由）", "IRREGULAR_MAPPINGS 与真实 mapper 不符（过期条目必须删除/修正）：" + staleDocs.map(([f, d]) => `${f} 记为 ${d.backend}，mapper 实为 ${mapperPairs.get(f) ?? "未映射"}`).join("；"));
const emptyReason = actualIrregular.filter(([f]) => IRREGULAR_MAPPINGS[f] && !String(IRREGULAR_MAPPINGS[f].reason ?? "").trim());
check(!emptyReason.length, "IRREGULAR_MAPPINGS 每条都写了理由（非空）", `IRREGULAR_MAPPINGS 有条目缺理由：${emptyReason.map(([f]) => f).join("、")}`);

const emptyAllow = [...ALLOWED_MISSING].filter(([, r]) => !String(r ?? "").trim());
check(!emptyAllow.length, `ALLOWED_MISSING 例外 ${ALLOWED_MISSING.size} 项，每项都有理由`, `ALLOWED_MISSING 有条目缺理由：${emptyAllow.map(([f]) => f).join("、")}`);
const unknownAllow = [...ALLOWED_MISSING.keys()].filter((f) => !recordFields.includes(f));
check(!unknownAllow.length, "ALLOWED_MISSING 无幽灵条目（每个 key 都真的声明在 StockRecord 里）", `ALLOWED_MISSING 有过期条目（StockRecord 已无此字段）：${unknownAllow.join("、")}`);

const candidatesFor = (field) => {
  const snake = camelToSnake(field);
  return [...new Set([mapperPairs.get(field), snake, `${snake}_ttm`].filter(Boolean))];
};
const EXCEPTIONS = [];
for (const field of recordFields) {
  const candidates = candidatesFor(field), hit = candidates.find((c) => backendFields.has(c));
  if (hit) { pass(`StockRecord.${field} → ${hit}（${hit === mapperPairs.get(field) ? "mapper" : hit === camelToSnake(field) ? "camelCase" : "别名"}）`); continue; }
  const reason = ALLOWED_MISSING.get(field);
  if (reason !== undefined) { EXCEPTIONS.push({ field, reason, lookedFor: candidates }); pass(`StockRecord.${field} 例外豁免（${reason}）`); continue; }
  fail(`StockRecord.${field} has no backend field (looked for ${candidates.join(" / ")}) — 前端不许声明后端不存在的字段（见 ${PLAN_REF}）`);
}

const ignoredByFrontend = [...backendFields].filter((b) => !recordFields.some((f) => candidatesFor(f).includes(b)));
pass(`单向断言：后端 ${backendFields.size} 个字段里有 ${ignoredByFrontend.length} 个前端不声明（合法忽略，不报错，勿加反向断言）`);
bailIfFailed();
console.log(`\n✔ 前端字段 ⊆ 后端 schema 契约通过：StockRecord 全部 ${recordFields.length} 个字段都能在 StockOut/StockEnrichedOut（${backendFields.size} 个字段）里找到，例外 ${EXCEPTIONS.length} 项`);
