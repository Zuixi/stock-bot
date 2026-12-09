// 路由迁移门禁（S1.1）：以 src/app/router/route-manifest.ts 为唯一真相，双向核对 IA §4 与 ARCHITECTURE §6。
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { createGate, FRONTEND_ROOT as root, walkFiles } from "./lib/source-scan.mjs";

const { ROUTES, NAV_ROOTS, MARKET_MODULE_TREE, NEWS_MODULE_TREE, SENTIMENT_MODULE_TREE, RISK_MODULE_TREE, getPageRoutes, getRedirectRoutes, getPlaceholderRoutes, getRoutePaths } =
  await import(pathToFileURL(join(root, "src/app/router/route-manifest.ts")).href);

const declaredRoutes = ROUTES;
const declaredPaths = getRoutePaths();
const routeRedirects = new Map(getRedirectRoutes().map((r) => [r.path, r.redirectTo]));
const { pass, fail, check, ...gate } = createGate();

const KEEP = [
  "/", "/login", "/market",
  "/market/industry/:level1Code", "/market/industry/:level1Code/:level2Code",
  "/market/hot-sectors/:category", "/market/concept/:boardCode",
];
const REDIRECTS = [
  { from: "/market/category", to: "/market/industry" },
  { from: "/index/:tsCode", to: "/market/index/:tsCode" },
  { from: "/stock/:symbol", to: "/company/:symbol" },
  { from: "/research", to: "/industry" },
  { from: "/research/:industryKey", to: "/industry/:industryKey" },
  { from: "/tags", to: "/me?tab=tags" },
  { from: "/tags/:tagName", to: "/me?tab=tags&name=:tagName" },
];
const NEW_TARGETS = [
  "/market/industry", "/market/index/:tsCode", "/company", "/company/:symbol",
  "/industry", "/industry/:industryKey", "/me", "/search",
];
const NEW_S1_ROUTES = [
  "/market/global", "/market/industry/:level1Code/:level2Code/:level3Code", "/market/heatmap",
  "/market/data-sources", "/market/sentiment/:metric", "/market/rankings/:key",
  "/market/regulatory", "/admin/users", "/change-password", "/watchlist",
  "/news/announcements", "/news/policy", "/news/research", "/news/flash",
  "/news/dragon-tiger", "/news/block-trades",
  "/risk/positions", "/risk/portfolio", "/risk/systemic", "/risk/rules",
];
const PLACEHOLDER_CONTRACT = ["/macro", "/valuegraph", "/trade", "/search"];
const ALLOWED_EXTRA = [
  ...NAV_ROOTS.map((n) => n.path),
  "/market/index/:tsCode", "/company/:symbol", "/industry/:industryKey", "/me", "/search", "/market/industry", "",
];

function targetResolves(target, declared) {
  const concrete = target.split("?")[0].split("/").map((s) => (s.startsWith(":") ? `x-${s.slice(1)}` : s)).join("/");
  return declared.some((p) =>
    new RegExp(`^${p.split("/").map((s) => (s.startsWith(":") ? "[^/]+" : s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))).join("/")}$`).test(concrete)
  );
}

function splitMdRow(line) {
  const cells = [];
  let buf = "", inCode = false;
  for (const ch of line) {
    if (ch === "`") inCode = !inCode;
    if (ch === "|" && !inCode) { cells.push(buf); buf = ""; } else buf += ch;
  }
  cells.push(buf);
  return cells;
}

// 1–4：旧 14 条、redirect 一致与可达、新目标、导航根
const legacy = [...KEEP, ...REDIRECTS.map((r) => r.from)];
for (const path of legacy) check(declaredPaths.includes(path), `旧路由仍声明：${path}`, `旧路由丢失：${path}`);
for (const { from, to } of REDIRECTS) {
  const actual = routeRedirects.get(from);
  if (actual === undefined) fail(`redirect 未实现：${from} → ${to}`);
  else check(actual === to, `redirect 一致：${from} → ${to}`, `redirect 目标不符：${from} → ${actual}（契约 ${to}）`);
}
for (const { from, to } of REDIRECTS) {
  check(targetResolves(to, declaredPaths), `redirect 目标可达：${to} ← ${from}`, `redirect 目标仍是 404：${to}（来自 ${from}）`);
}
for (const target of NEW_TARGETS) check(declaredPaths.includes(target), `新目标路由已建立：${target}`, `新目标路由缺失：${target}`);
for (const nav of NAV_ROOTS) {
  check(declaredPaths.includes(nav.path), `一级导航根可达：${nav.path}`, `一级导航根缺失：${nav.path}`);
  if (!nav.title || !String(nav.title).trim()) fail(`导航缺标题：${nav.path}`);
}
check(NAV_ROOTS.length === 10, `顶栏一级导航 = ${NAV_ROOTS.length} 个（IA §1）`, `顶栏一级导航 = ${NAV_ROOTS.length} 个，契约 10 个`);
check(new Set(NAV_ROOTS.map((n) => n.path)).size === NAV_ROOTS.length, "顶栏导航 path 无重复", "顶栏导航 path 有重复");

// 模块树叶子可达校验
const treePaths = [];
const collectTreePaths = (nodes) => {
  for (const node of nodes) {
    if (node.path) treePaths.push(node.path);
    if (node.children) collectTreePaths(node.children);
  }
};
collectTreePaths(MARKET_MODULE_TREE);
collectTreePaths(NEWS_MODULE_TREE);
collectTreePaths(SENTIMENT_MODULE_TREE);
collectTreePaths(RISK_MODULE_TREE);
const treeMissing = treePaths.filter((path) => !targetResolves(path, declaredPaths));
if (!treePaths.length) fail("MARKET_MODULE_TREE 为空（/market 左树必须有目的地）");
else check(!treeMissing.length, `模块树 ${treePaths.length} 个叶子 path 全部命中已声明路由`, `模块树存在未声明路由（假链接）：${treeMissing.join("、")}`);

// 布局结构
const layoutKeys = new Set(declaredRoutes.filter((r) => r.kind === "layout").map((r) => r.key));
const badParent = declaredRoutes.filter((r) => r.parent && !layoutKeys.has(r.parent));
check(!badParent.length, `所有 parent 都指向已声明的 layout 路由（${layoutKeys.size} 个布局）`, `parent 指向不存在的 layout：${badParent.map((r) => `${r.path} → ${r.parent}`).join("、")}`);
const mustBeUnderLayout = declaredRoutes.filter((r) => r.kind !== "layout" && r.path !== "/");
const notUnderLayout = mustBeUnderLayout.filter((r) => r.parent !== "main");
check(
  !notUnderLayout.length,
  `除以 \`/\`（landing 独立布局）外全部路由都嵌在 MainLayout 下（${mustBeUnderLayout.length} 条）`,
  `以下路由未嵌在 MainLayout 下（顶栏/页脚不会渲染）：${notUnderLayout.map((r) => r.path).join("、")} —— 清单里要写 parent: "main"`
);
check(!declaredRoutes.some((r) => r.path === "/" && r.parent), "landing `/` 无 parent（独立布局，与改造前一致）", "landing `/` 不该有 parent（它不套 MainLayout）");

// 5：不许表外路由与 /calendar
const contract = new Set([...legacy, ...NEW_TARGETS, ...NEW_S1_ROUTES, ...ALLOWED_EXTRA]);
const offContract = declaredPaths.filter((p) => !contract.has(p));
for (const p of offContract) fail(`表外路由（未经 IA 冻结，需先改契约）：${p}`);
if (!offContract.length) pass(`清单内 ${declaredPaths.length} 条路由全部在契约内`);
check(!declaredPaths.includes("/calendar"), "不含 /calendar", "出现了被明确排除的 /calendar");

// 6：三类互斥 + 占位保护面
const redirectPaths = new Set(routeRedirects.keys());
const contractRedirectPaths = new Set(REDIRECTS.map((r) => r.from));
const undeclaredRedirects = [...redirectPaths].filter((p) => !contractRedirectPaths.has(p));
check(!undeclaredRedirects.length, `① redirect 集合 == 契约（${redirectPaths.size} 条，无"未声明的 redirect"）`, `① 存在未声明的 redirect 路由（清单 kind="redirect" 却不在契约）：${undeclaredRedirects.join("、")} —— 新增 redirect 必须同步改契约`);
const keepThatRedirect = KEEP.filter((p) => redirectPaths.has(p));
check(!keepThatRedirect.length, `② ${KEEP.length} 条保留均非 redirect（无保留行被偷换成 redirect）`, `② 保留路由被改成了 redirect：${keepThatRedirect.join("、")} —— 「保留（语义未变）」必须原地渲染真页面（Ruling 30/31）`);

const placeholderPaths = getPlaceholderRoutes().map((r) => r.path);
const placeholderMissing = PLACEHOLDER_CONTRACT.filter((p) => !placeholderPaths.includes(p));
const placeholderExtra = placeholderPaths.filter((p) => !PLACEHOLDER_CONTRACT.includes(p));
check(
  !placeholderMissing.length && !placeholderExtra.length,
  `占位路由集合 == 契约（${PLACEHOLDER_CONTRACT.length} 条，成员逐条一致）`,
  `占位路由集合与契约不符（契约 ${PLACEHOLDER_CONTRACT.length} 条，实得 ${placeholderPaths.length} 条）` +
    (placeholderMissing.length ? `\n      清单缺 isPlaceholder：${placeholderMissing.join("、")}` : "") +
    (placeholderExtra.length ? `\n      清单多 isPlaceholder：${placeholderExtra.join("、")}` : "")
);
check(!placeholderPaths.includes("/market/heatmap"), "`/market/heatmap` 已摘占位标志（S1.5 真热力图已落地，不得退回占位冒充「规划中」）", "`/market/heatmap` 仍是占位路由 —— S1.5 已兑现真实现，退回占位 = 功能性回退");
check(!placeholderPaths.includes("/news"), "`/news` 已摘占位标志（Wave 2 Plan 1 公告 Tab 已落地，不得退回占位）", "`/news` 仍是占位路由 —— Wave 2 Plan 1 已交付公告 Tab，退回占位 = 功能性回退");
check(!placeholderPaths.includes("/company"), "`/company` 已摘占位标志（公司分析覆盖池与排雷筛选已落地，不得退回占位）", "`/company` 仍是占位路由 —— Phase 1 覆盖池已交付，退回占位 = 功能性回退");
check(!placeholderPaths.includes("/strategy"), "`/strategy` 已摘占位标志（策略引擎工作台与回测诊断已落地，不得退回占位）", "`/strategy` 仍是占位路由 —— 策略引擎已交付，退回占位 = 功能性回退");
check(!placeholderPaths.includes("/risk"), "`/risk` 已摘占位标志（风险管理工作台已落地，不得退回占位）", "`/risk` 仍是占位路由 —— 风险管理工作台已交付，退回占位 = 功能性回退");

const placeholderTargets = [...routeRedirects.entries()].filter(([, to]) => placeholderPaths.includes(to.split("?")[0]));
check(!placeholderTargets.length, `③ redirect 目标无「规划中」占位页（占位路由共 ${placeholderPaths.length} 条：${placeholderPaths.join("、")}）`, `③ redirect 目标是「规划中」占位页：${placeholderTargets.map(([f, t]) => `${f} → ${t}`).join("、")} —— 来源今天有真页面时这是功能性回退，应退回「保留」`);

const placeholderNoComp = getPlaceholderRoutes().filter((r) => !r.component);
check(!placeholderNoComp.length, `占位路由都挂了页面组件（${placeholderPaths.length} 条）`, `占位路由未挂页面组件：${placeholderNoComp.map((r) => r.path).join("、")}`);

const elementsSource = readFileSync(join(root, "src/app/router/route-elements.tsx"), "utf8");
const noticeKeys = [...elementsSource.matchAll(/^\s*"([^"]+)":\s*\{/gm)].map((m) => m[1]);
const missingNotice = placeholderPaths.filter((p) => !noticeKeys.includes(p));
check(!missingNotice.length, `占位通告映射覆盖全部占位路由（${placeholderPaths.length} 条）`, `占位路由缺少 PLACEHOLDER_NOTICE 文案：${missingNotice.join("、")}`);

const pageModules = new Map([...elementsSource.matchAll(/^\s*(\w+):\s*lazy\(\(\) => import\("@\/pages\/([^"]+)"\)\)/gm)].map((m) => [m[1], m[2]]));
const pageComponentKeys = new Set([...elementsSource.matchAll(/^\s*(\w+):\s*lazy\(/gm)].map((m) => m[1]));
const missingComponent = getPageRoutes().filter((r) => !pageComponentKeys.has(r.component)).map((r) => `${r.path} → ${r.component}`);
check(!missingComponent.length, `清单里每条 page 路由的 component 都已注册到 PAGES（${getPageRoutes().length} 条）`, `清单引用了未注册的 component：${missingComponent.join("、")}`);

const redirectRouteCount = [...redirectPaths].filter((p) => contractRedirectPaths.has(p)).length;
check(redirectRouteCount === REDIRECTS.length, `redirect 条数 = ${REDIRECTS.length}（不多不少）`, `redirect 条数 = ${redirectRouteCount}，契约 ${REDIRECTS.length}`);
const keepDeclared = KEEP.filter((p) => declaredPaths.includes(p)).length;
check(keepDeclared === KEEP.length, `保留条数 = ${KEEP.length}（不多不少）`, `保留条数 = ${keepDeclared}，契约 ${KEEP.length}`);
const redirectMissingTarget = getRedirectRoutes().filter((r) => !r.redirectTo);
check(!redirectMissingTarget.length, "每条 redirect 都声明了 redirectTo", `redirect 缺少 redirectTo：${redirectMissingTarget.map((r) => r.path).join("、")}`);

// 7：站内链接无已迁移旧裸路径（/watchlist 已升回真页面）
const FORBIDDEN_LITERALS = ["/research", "/tags", "/index"];
const QUOTES = ['"', "'", "`"];
let literalHits = 0;
for (const file of walkFiles(join(root, "src"), /\.(ts|tsx)$/)) {
  const rel = file.slice(root.length + 1);
  if (rel === "src/app/router/route-manifest.ts") continue;
  for (const [idx, line] of readFileSync(file, "utf8").split("\n").entries()) {
    if (/^\s*(import|export)\b/.test(line) || /^\s*(\/\/|\*|\/\*|\{\/\*)/.test(line)) continue;
    for (const literal of FORBIDDEN_LITERALS) {
      if (QUOTES.some((q) => line.includes(q + literal + q))) {
        fail(`站内链接写了已迁移的旧裸路径：${rel}:${idx + 1} 含 "${literal}"（应写规范路由）`);
        literalHits += 1;
      }
    }
  }
}
if (!literalHits) pass("站内链接无已迁移旧裸路径字面量（import/export 行、注释行与清单文件除外）");

// 8：IA §4 表 ↔ 清单双向比对
const ia = readFileSync(join(root, "..", "docs/design/ia-investment-research-platform.md"), "utf8");
const iaRedirects = [], iaKeeps = [], iaS1Paths = [];
for (const line of ia.split("\n")) {
  const cells = splitMdRow(line);
  if (cells.length >= 6 && /^\s*\d+\s*$/.test(cells[1])) {
    const m = cells[2].match(/`([^`]+)`/);
    if (m) {
      const action = cells[4].trim();
      if (action === "redirect") iaRedirects.push(m[1].trim());
      else if (action.startsWith("保留")) iaKeeps.push(m[1].trim());
    }
  }
  if (line.trim().startsWith("|")) {
    const trimmed = cells.slice(1, -1).map((c) => c.trim());
    if (trimmed.length === 4) { const m = trimmed[0].match(/`(\/[^`]*)`/); if (m) iaS1Paths.push(m[1]); }
  }
}
const cmp = (label, docList, manifestList) => {
  const a = [...docList].sort().join(" | "), b = [...manifestList].sort().join(" | ");
  check(a === b, `IA §4 表与清单契约一致（${label}：${docList.length} 条）`, `IA §4 表与清单契约不一致（${label}）\n      IA   = ${a}\n      清单 = ${b}`);
};
cmp("redirect 成员", iaRedirects, REDIRECTS.map((r) => r.from));
cmp("保留成员", iaKeeps, KEEP);

const groups = [...ia.matchAll(/^> - \*\*(\d+) 条\*\*[（(][^)）]*[)）]：([^—]+)——/gm)].map((m) => ({
  count: Number(m[1]),
  members: [...m[2].matchAll(/`([^`]+)`\s*→/g)].map((x) => x[1]),
}));
const sumDeclared = groups.reduce((acc, g) => acc + g.count, 0);
const sumMembers = groups.reduce((acc, g) => acc + g.members.length, 0);
check(
  groups.length && sumDeclared === sumMembers && sumDeclared === REDIRECTS.length,
  `净效果块算术自洽：分组合计 ${groups.map((g) => g.count).join(" + ")} = ${sumDeclared}，成员数 ${sumMembers}`,
  `净效果块算术不自洽：声明的分组合计 ${groups.map((g) => g.count).join(" + ")} = ${sumDeclared}，实际成员 ${sumMembers}，契约 ${REDIRECTS.length}`
);

const sumLine = ia.match(/^> 合计 \*\*([\d\s+]+)= (\d+)\*\*/m);
if (sumLine) {
  const [, expr, total] = sumLine;
  const exprSum = expr.split("+").reduce((a, x) => a + Number(x.trim()), 0);
  check(exprSum === Number(total) && exprSum === REDIRECTS.length, `净效果块合计式自洽：${expr.trim()} = ${total}（= 契约 ${REDIRECTS.length}）`, `净效果块合计式不自洽：${expr.trim()} = ${total}，实际求和 ${exprSum}，契约 ${REDIRECTS.length}`);
} else fail("净效果块缺少 `> 合计 **a + b + c = N**` 形式的声明（无法机械比对）");

const contractNums = ia.match(/\*\*(\d+) 条 redirect、(\d+) 条保留\*\*/);
if (contractNums) {
  const [, rd, kp] = contractNums;
  check(Number(rd) === REDIRECTS.length && Number(kp) === KEEP.length, `redirect 契约段声明的条数与契约一致（${rd} redirect + ${kp} 保留）`, `redirect 契约段声明的条数不符：文档 ${rd} redirect + ${kp} 保留，契约 ${REDIRECTS.length} + ${KEEP.length}`);
} else fail("redirect 契约段缺少「N 条 redirect、M 条保留」的声明（无法机械比对）");

// 8b：S1.x 新增路由双向比对
const iaS1Key = [...iaS1Paths].sort().join(" | "), newS1Key = [...NEW_S1_ROUTES].sort().join(" | ");
check(iaS1Key === newS1Key, `IA §4「S1.x 新增路由」表与清单契约一致（${iaS1Paths.length} 条）`, `IA §4「S1.x 新增路由」表与清单契约不一致\n      IA   = ${iaS1Key}\n      清单 = ${newS1Key} —— 新增真功能路由必须同时登记 IA §4 本表与 check-routes.mjs 的 NEW_S1_ROUTES`);
for (const path of NEW_S1_ROUTES) check(declaredPaths.includes(path), `S1.x 新增路由已声明：${path}`, `S1.x 新增路由缺失：${path}（IA §4 已登记，清单里却没有）`);
const s1CountLine = ia.match(/\*\*S1\.x 新增路由共 (\d+) 条\*\*/) || ia.match(/\*\*共 (\d+) 条\*\*/);
if (!s1CountLine) fail("IA §4「S1.x 新增路由」块缺少「**S1.x 新增路由共 N 条**」的声明（无法机械比对）");
else check(Number(s1CountLine[1]) === NEW_S1_ROUTES.length, `IA §4「S1.x 新增路由」声明的条数与契约一致（${s1CountLine[1]} 条）`, `IA §4「S1.x 新增路由」声明的条数不符：文档 ${s1CountLine[1]} 条，契约 ${NEW_S1_ROUTES.length} 条`);

// 9：ARCHITECTURE §6 路由一览 ↔ 清单双向比对
const archDoc = readFileSync(join(root, "..", "docs/architecture/frontend/ARCHITECTURE.md"), "utf8");
const sec6 = archDoc.split(/^## /m).find((s) => s.startsWith("6. "));
if (!sec6) {
  fail("ARCHITECTURE.md 找不到「## 6. 路由一览」小节（前端当前态权威文档）");
} else {
  const pointerLines = sec6.split("\n").filter((l) => l.includes("为准"));
  const badPointer = pointerLines.filter((l) => !l.includes("route-manifest.ts") || l.includes("index.tsx"));
  if (!pointerLines.length) fail("ARCHITECTURE §6 缺「以 … 为准」的表尾指针句（没有它就无法机械判定谁是权威来源）");
  else check(!badPointer.length, `ARCHITECTURE §6 指针句指向 \`route-manifest.ts\`（"为准"句 ${pointerLines.length} 条，无一条指向 index.tsx）`, "ARCHITECTURE §6 指针句未指向 `route-manifest.ts`（表尾指针必须写清单，index.tsx 只由清单生成 `<Route>`）：" + `\n      ${badPointer.map((l) => (l.trim().length > 90 ? `${l.trim().slice(0, 90)}…` : l.trim())).join("\n      ")}`);

  const docRowList = [], layoutRows = [];
  for (const line of sec6.split("\n")) {
    if (!line.trim().startsWith("|")) continue;
    const cells = line.split("|").slice(1, -1).map((c) => c.trim());
    if (cells.length < 5) continue;
    const pathCell = cells[0].match(/`(\/[^`]*)`/);
    if (pathCell) docRowList.push({ path: pathCell[1], cells });
    else if (cells[1] === "layout") layoutRows.push(cells);
  }
  const docPathList = docRowList.map((r) => r.path);
  const dupPaths = [...new Set(docPathList.filter((p, i) => docPathList.indexOf(p) !== i))];
  check(!dupPaths.length, `ARCHITECTURE §6 每行路径唯一（${docPathList.length} 行，无重复）`, `ARCHITECTURE §6 有重复行（同一路由只许出现一次）：${dupPaths.join("、")}`);
  const docRows = new Map(docRowList.map((r) => [r.path, r.cells]));
  check(layoutRows.length === 1, "ARCHITECTURE §6 含且仅含 1 行 `kind = layout` 的 MainLayout 外壳行", `ARCHITECTURE §6 的 \`kind = layout\` 外壳行 = ${layoutRows.length} 行，应为 1 行`);

  const manifestPathList = declaredRoutes.filter((r) => r.kind !== "layout").map((r) => r.path);
  const missingInDoc = manifestPathList.filter((p) => !docRows.has(p));
  const extraInDoc = [...docRows.keys()].filter((p) => !manifestPathList.includes(p));
  check(
    !missingInDoc.length && !extraInDoc.length,
    `ARCHITECTURE §6 表 ↔ 清单**路径集合双向一致**（表 ${docPathList.length} 行 / 清单 ${manifestPathList.length} 条）`,
    "ARCHITECTURE §6 表与清单路径集合不一致" +
      (missingInDoc.length ? `\n      清单有、表里没有：${missingInDoc.join("、")}` : "") +
      (extraInDoc.length ? `\n      表里有、清单没有：${extraInDoc.join("、")}` : "")
  );

  const docDrift = [];
  for (const route of declaredRoutes) {
    if (route.kind === "layout") continue;
    const cells = docRows.get(route.path);
    if (!cells) continue;
    const expectKind = route.kind === "page" && route.isPlaceholder ? "page（占位）" : route.kind;
    if (cells[1] !== expectKind) docDrift.push(`${route.path}：kind 列 = ${cells[1]}，应为 ${expectKind}`);
    if (route.kind === "page" && route.component) {
      const dir = pageModules.get(route.component);
      if (!dir) docDrift.push(`${route.path}：页面目录不可解析（${route.component} 未注册成 \`lazy(() => import("@/pages/<dir>"))\`）`);
      else if (!cells[2].includes(`pages/${dir}`)) docDrift.push(`${route.path}：页面目录应为 pages/${dir}`);
      if (!cells[2].includes(`\`${route.component}\``)) docDrift.push(`${route.path}：未写出组件名 ${route.component}`);
    }
    if (route.kind === "redirect" && !cells[2].includes(`→ \`${route.redirectTo}\``)) docDrift.push(`${route.path}：去向应为 → \`${route.redirectTo}\``);
    if (route.permission && !cells[3].includes(route.permission)) docDrift.push(`${route.path}：鉴权列缺 ${route.permission}`);
    if (route.requiresAuth && !cells[3].includes("需登录")) docDrift.push(`${route.path}：鉴权列缺「需登录」`);
    if (!route.permission && !route.requiresAuth) {
      if (cells[3].includes("需登录")) docDrift.push(`${route.path}：鉴权列写了「需登录」，但清单未标 requiresAuth`);
      const permLike = cells[3].match(/[a-z_]+:[a-z_]+/);
      if (permLike) docDrift.push(`${route.path}：鉴权列写了权限 ${permLike[0]}，但清单未标 permission`);
    }
  }
  check(!docDrift.length, `ARCHITECTURE §6 逐行字段（kind / 页面目录 / 组件 / 去向 / 鉴权）与清单一致（${manifestPathList.length} 条）`, `ARCHITECTURE §6 逐行字段与清单不一致：\n      ${docDrift.join("\n      ")}`);
}

// 10：错误边界按路由模式归一（不许用 key={pathname}）
const appSource = readFileSync(join(root, "src/App.tsx"), "utf8");
if (/<ErrorBoundary\s+key=\{pathname\}/.test(appSource)) fail("App.tsx 的 RouteErrorBoundary 又用 `key={pathname}` 了：参数化路由换参数会整树重挂（症状：切指标整页抖动/丢滚动）。改用 `routePatternKey(pathname)`");
else if (!appSource.includes("routePatternKey")) fail("App.tsx 未引用 routePatternKey：错误边界无法在「同页换参数」时保持挂载");
else if (!existsSync(join(root, "src/app/router/routeKey.ts"))) fail("缺少 src/app/router/routeKey.ts（路由模式键的实现文件）");
else pass("错误边界按路由模式重置（同页换参数不整树重挂）");

if (gate.failed) { console.log(`\n路由迁移门禁未通过：${gate.failed} 项`); process.exit(1); }
console.log(`\n路由迁移门禁通过：旧 ${legacy.length} 条全覆盖（${REDIRECTS.length} redirect + ${KEEP.length} 保留），${NEW_TARGETS.length} 条新目标已建立，占位路由 ${placeholderPaths.length} 条`);
