// 原始 ISO 时间戳门禁（Phase 0.6 / §8.2）：用 TS AST 扫描 .tsx 字面量与 JSX 文本。
import { readFileSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";
import { parseSource, walk } from "./lib/ast-scan.mjs";
import { createGate, FRONTEND_ROOT as root, walkFiles } from "./lib/source-scan.mjs";

const ISO_PATTERN = /\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;
const { pass, fail, ...gate } = createGate();
const files = walkFiles(join(root, "src"), /\.tsx$/);
let hits = 0;
let scannedStrings = 0;

for (const file of files) {
  const rel = file.slice(root.length + 1);
  const raw = readFileSync(file, "utf8");
  let sf;
  try {
    sf = parseSource(file, raw, (msg) => fail(`${msg} —— 该文件已从本门禁视野里消失，必须修好语法才能被校验`));
  } catch (err) {
    fail(`${rel} 解析失败：${err.message}`);
    continue;
  }

  const checkText = (text, pos, kind) => {
    scannedStrings += 1;
    if (!ISO_PATTERN.test(text)) return;
    const offset = text.search(ISO_PATTERN);
    const line = sf.getLineAndCharacterOfPosition(pos).line + 1 + (text.slice(0, offset).match(/\n/g)?.length ?? 0);
    fail(`${rel}:${line} ${kind} 含原始 ISO 时间戳「${text.slice(offset, offset + 16)}」 —— 日期一律走 shared/ui/date.ts 的格式化入口，禁止机器串上屏`);
    hits += 1;
  };

  walk(sf, (node) => {
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      checkText(node.text, node.getStart(sf), "字符串字面量");
    } else if (ts.isTemplateExpression(node)) {
      for (const span of [node.head, ...node.templateSpans.map((s) => s.literal)]) {
        checkText(span.text, span.getStart(sf), "模板串片段");
      }
    } else if (ts.isJsxText(node)) {
      checkText(node.text, node.getStart(sf), "JSX 文本节点");
    }
  });
}

if (hits === 0) {
  pass(`未发现源码写死的原始 ISO 时间戳（扫描 ${files.length} 个 .tsx / ${scannedStrings} 段文本；注释与正则由 AST 排除）`);
}
console.log("\n提示：本门禁只覆盖**源码字面量**。后端 payload 里的 ISO（如 {index.asof} 直出）由 e2e/noRawIso.spec.ts 在运行时页面文本上扫描。");
if (gate.failed) {
  console.log(`\n原始 ISO 时间戳门禁未通过：${gate.failed} 处`);
  process.exit(1);
}
process.exit(0);
