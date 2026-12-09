#!/usr/bin/env bash
# 完成前自检门禁。用法：bash scripts/self_review.sh [--full]
set -uo pipefail
cd "$(dirname "$0")/.."; ROOT="$(pwd)"
if [ -z "${UV_CACHE_DIR:-}" ]; then UV_CACHE_DIR="$ROOT/backend/.uv-cache"; export UV_CACHE_DIR; fi
FULL=0; [ "${1:-}" = "--full" ] && FULL=1; fails=0
ok()   { echo "  ✔ $*"; }; warn() { echo "  ⚠ $*"; }; fail() { echo "  ✘ $*"; fails=$((fails + 1)); }
BASE_REF=$(git merge-base origin/main HEAD 2>/dev/null || true)
CHANGED=$({ git diff --name-only HEAD 2>/dev/null; git ls-files --others --exclude-standard 2>/dev/null; [ -n "$BASE_REF" ] && git diff --name-only "$BASE_REF"..HEAD 2>/dev/null; } | grep -v '^$' | sort -u)
PY=$(printf '%s\n' "$CHANGED" | grep -E '^backend/.*\.py$' | while IFS= read -r f; do [ -f "$f" ] && printf '%s\n' "${f#backend/}"; done || true)
TS=$(printf '%s\n' "$CHANGED" | grep -E '^frontend/.*\.(ts|tsx)$' || true)
MD=$(printf '%s\n' "$CHANGED" | grep -E '\.md$' || true)
echo "== [1/4] 空白与冲突标记 =="; ws_bad=0
git diff --check || { fail "工作区空白/冲突错误"; ws_bad=1; }
git diff --cached --check 2>/dev/null || { fail "暂存区空白/冲突错误"; ws_bad=1; }
[ -n "$BASE_REF" ] && { git diff --check "$BASE_REF"..HEAD || { fail "已提交范围空白/冲突错误"; ws_bad=1; }; }
[ "$ws_bad" = 0 ] && ok "diff --check 通过"
echo; echo "== [2/4] 后端 lint 与 shell 检查 =="
if [ -n "$PY" ]; then
  (cd backend && uv run ruff check $PY) && ok "ruff check 通过" || fail "ruff check 未通过"
  (cd backend && uv run ruff format --check $PY) && ok "ruff format --check 通过" || fail "ruff format 未通过（跑 \`uv run ruff format <files>\`）"
fi
bash scripts/shell_hazard_check.sh > /tmp/hazard.out 2>&1 && ok "shell 陷阱检查通过" || { fail "shell 陷阱检查未通过"; grep '✘' /tmp/hazard.out | head -10; }
[ -n "$CHANGED" ] && { echo; bash scripts/slop_scan.sh || true; }
echo; echo "== [3/4] 文档与契约门禁 =="
[ -n "$MD" ] && { grep -q '^docs/Changelog.md$' <<< "$MD" && ok "Changelog 已在改动集中" || warn "改动涉及 .md 但未触及 docs/Changelog.md"; }
bash scripts/doc_gate.sh > /tmp/doc_gate.out 2>&1 && ok "doc_gate 通过（$(grep -c '✔' /tmp/doc_gate.out) 项）" || { fail "doc_gate 未通过"; grep '✘' /tmp/doc_gate.out | head -20; }
(cd backend && uv run python scripts/check_metric_dictionary.py > /tmp/metric_dict.out 2>&1) && ok "metric dictionary 一致" || { fail "metric dictionary 漂移"; tail -10 /tmp/metric_dict.out; }
if [ ! -d "backend/.venv" ]; then
  warn "未找到 backend/.venv，跳过 OpenAPI<->TS 契约门禁"
elif (cd backend && uv run python ../scripts/check_openapi_ts_contract.py > /tmp/openapi_ts.out 2>&1); then
  ok "$(tail -1 /tmp/openapi_ts.out)"
else
  fail "OpenAPI<->TS 契约门禁未通过"
  tail -20 /tmp/openapi_ts.out
fi
fe_check() {
  local out="/tmp/fe_${1//:/_}.out"
  if ! command -v node >/dev/null 2>&1; then warn "未找到 node，跳过 $1"
  elif [ ! -f "frontend/scripts/$2" ]; then fail "frontend/scripts/$2 不存在"
  elif (cd frontend && npm run --silent "$1" > "$out" 2>&1); then
    [ "$4" = 1 ] && ok "$1 通过（$(grep -c '^PASS' "$out") 项）" || ok "$1 通过"
  else fail "$3 未通过（npm run $1）"; [ "$4" = 1 ] && grep '^FAIL' "$out" | head -20 || head -20 "$out"; fi
}
fe_check check:routes       check-routes.mjs       "路由迁移门禁"     1
fe_check check:api-fields   check-api-fields.mjs   "前端字段契约门禁" 1
fe_check check:chart-theme  check-chart-theme.mjs  "图表主题门禁"     1
fe_check check:data-display check-data-display.mjs "数字展示门禁"     0
if [ "$FULL" = 1 ]; then
  echo; echo "== [4/4] 全量门禁 (--full) =="
  [ -n "$PY" ] && { (cd backend && uv run mypy app) || fail "mypy 未通过"; }
  (cd backend && TUSHARE_TOKEN= uv run pytest -m "not e2e and not bench" -q --no-cov) || fail "后端测试未通过"
  [ -n "$TS" ] && { (cd frontend && npx tsc --noEmit) || fail "前端 tsc 未通过"; }
fi
echo; [ "$fails" -eq 0 ] && { echo "✔ self_review 通过"; exit 0; }
echo "✘ self_review 失败：${fails} 项未通过"; exit 1
