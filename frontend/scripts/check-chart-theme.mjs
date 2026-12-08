// 图表主题门禁（P1-4 / F8）：from "echarts-for-react" 仅允许出现在白名单封装内。
import { existsSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { createGate, FRONTEND_ROOT as root, walkFiles } from "./lib/source-scan.mjs";

const ALLOWED = ["src/shared/ui/EChart.tsx", "src/shared/ui/kline/KlineChart.tsx"];
const DIRECT_USE = /from\s+["']echarts-for-react(?:\/[^"']*)?["']/;
const { pass, fail, ...gate } = createGate();

for (const allowed of ALLOWED) {
  existsSync(join(root, allowed))
    ? pass(`白名单文件存在：${allowed}`)
    : fail(`白名单文件不存在：${allowed} —— 图表主题封装的落点变了，本门禁需同步更新白名单`);
}

const files = walkFiles(join(root, "src"), /\.(ts|tsx)$/).sort();
let allowedHits = 0;
for (const file of files) {
  const rel = relative(root, file).split("\\").join("/");
  for (const [idx, line] of readFileSync(file, "utf8").split("\n").entries()) {
    if (!DIRECT_USE.test(line)) continue;
    if (ALLOWED.includes(rel)) {
      allowedHits += 1;
      pass(`白名单内引用：${rel}:${idx + 1}`);
    } else {
      fail(`${rel}:${idx + 1} 直接使用 echarts-for-react，绕过 EChart 的主题注入（见 plans P1-4）`);
    }
  }
}

if (gate.failed) {
  console.log(`\n图表主题门禁未通过：${gate.failed} 项（暗色下轴/图例不会跟随主题）`);
  process.exit(1);
}
console.log(`\n✔ 图表主题门禁通过：扫描 ${files.length} 个文件，echarts-for-react 仅出现在白名单（${allowedHits} 处：${ALLOWED.join("、")}）`);
