#!/usr/bin/env bash
# 自检探测器：对 git diff 按 best-practices 映射表 grep + 品牌字标硬探针。
set -uo pipefail
cd "$(dirname "$0")/.."
DIFF=""; [ -t 0 ] || DIFF=$(cat)
if [ -z "$DIFF" ]; then
  DIFF=$(git diff HEAD 2>/dev/null; git diff --cached HEAD 2>/dev/null)
  UNTRACKED=$(git ls-files --others --exclude-standard 2>/dev/null | tr '\n' '\0' | xargs -0 cat 2>/dev/null || true)
  DIFF="$DIFF
$UNTRACKED"
fi
[ -z "$DIFF" ] && { echo "（无 diff，跳过 slop_scan）"; exit 0; }
scan() { grep -qiE "$2" <<< "$DIFF" && echo "  → $1 — 复核 docs/references/best-practices.md" || true; }
echo "== slop_scan（探测器映射） =="
scan "数据源与采集" "source|registry|mock|trade_cal|ZoneInfo|Asia/Shanghai|to_thread|RUN_SCHEDULER|scheduler|worker|QUEUES|_get_tushare|TUSHARE_TOKEN"
scan "数据库与性能" "DISTINCT ON|LATERAL|N\\+1|index\\(|ON CONFLICT|COALESCE|::date"
scan "Docker 与部署" "Dockerfile|dockerignore|COPY --from|resolver|target: runtime|seed|service_completed_successfully"
scan "前端" "antd|EChart|notMerge|toFixed|formatCap|unit|rowKey|CheckableTag|Segmented|Tooltip"
scan "测试与 E2E" "playwright|getByText|toContainText|toBeVisible|getByRole\\(\"radio\"\\)|strict"
scan "架构与分层" "schema|repository|_dispatch_task|QUEUES|JWT|mTLS|whitelist"
scan "指标建模与规则引擎" "metric_key|freq|period|rollup|report_version|calc_method|match"
scan "工程流程与文档" "Alembic|revision|Changelog|AGENTS|best-practices|docker-compose"
brand=$(grep -rn --include=*.tsx --include=*.ts --include=*.html --include=*.css -e "Stock Bot" frontend/src frontend/index.html frontend/public frontend/e2e 2>/dev/null || true)
[ -n "$brand" ] && { echo "  ✘ 品牌字标漂移（应为 StockBot）："; printf '%s\n' "$brand" | sed 's/^/      /'; exit 1; }
echo "  ✓ 品牌字标探针：frontend 全树 0 处「Stock Bot」"
