#!/usr/bin/env bash
# 文档系统门禁（13 项，覆盖 docs/** 与 plans/**；exit 0=通过含告警，1=硬失败）
set -uo pipefail
cd "$(dirname "$0")/.."
fails=0; WARNS=0; bad_cnt=0
sec()  { echo; echo "== [$1/13] $2 =="; bad_cnt=0; }
ok()   { echo "  ✔ $*"; }
warn() { echo "  ⚠ $*"; WARNS=$((WARNS + 1)); }
fail() { echo "  ✘ $1"; [ -n "${2:-}" ] && echo "      hint: $2"; fails=$((fails + 1)); bad_cnt=1; }
DECISIONS_DIR="docs/decisions"; DEPLOY_DOC="docs/deployment/index.md"
TESTING_DOC="docs/testing/index.md"; FEATURES_DOC="docs/features.md"; ADR_BASE="${DOC_GATE_ADR_BASE:-HEAD}"
git rev-parse --verify -q "$ADR_BASE^{commit}" >/dev/null 2>&1 || { fail "ADR 基准无法解析：${DOC_GATE_ADR_BASE:-}"; ADR_BASE="HEAD"; }
sec 1 "ADR 只增不改"
if [ -d "$DECISIONS_DIR" ]; then
  while IFS= read -r f; do
    [ -n "$f" ] && git cat-file -e "$ADR_BASE:$f" 2>/dev/null || continue
    bad=$(git diff -U0 "$ADR_BASE" -- "$f" | grep -E '^[+-]' | grep -vE '^(\+\+\+|---)' | grep -vE '^[+-](status|superseded-by):' || true)
    [ -n "$bad" ] && { fail "$f 正文被修改（ADR 只增不改）"; printf '%s\n' "$bad" | head -5; }
  done < <(find "$DECISIONS_DIR" -maxdepth 1 -name '[0-9][0-9][0-9][0-9]-*.md' | sort)
  [ "$bad_cnt" = 0 ] && ok "无已入库 ADR 正文被修改（基准 ${ADR_BASE:0:8}）"
else warn "无 $DECISIONS_DIR/"; fi
sec 2 "ADR 头部与编号"
if [ -d "$DECISIONS_DIR" ]; then
  expect=1
  for f in $(find "$DECISIONS_DIR" -maxdepth 1 -name '[0-9][0-9][0-9][0-9]-*.md' | sort); do
    num=$(basename "$f" | cut -c1-4 | sed 's/^0*//'); [ -z "$num" ] && num=0
    [ "$num" = "$expect" ] || fail "ADR 编号不连续：期望 $(printf '%04d' "$expect")，实际 $f"; expect=$((num + 1))
    for k in status date supersedes superseded-by; do grep -qE "^$k:" "$f" || fail "$f 缺头部 \`$k:\`"; done
    if grep -qE '^status: *superseded' "$f"; then
      target=$(grep -oE '^superseded-by: *[0-9]{4}' "$f" | grep -oE '[0-9]{4}' || true)
      tfile=$([ -n "$target" ] && find "$DECISIONS_DIR" -maxdepth 1 -name "$target-*.md" | head -1 || true)
      if [ -z "$target" ]; then fail "$f superseded-by 为空"
      elif [ -n "$tfile" ] && ! grep -qE "^supersedes: *$target" "$tfile"; then fail "$(basename "$f") 与 $target 未双向引用"; fi
    fi
  done
  [ "$bad_cnt" = 0 ] && ok "头部齐全、编号连续、superseded 双向引用正确"
fi
sec 3 "features.md 契约"
if [ -f "$FEATURES_DOC" ]; then
  for p in $(grep -oE '`frontend/src/(pages|features|shared)/[A-Za-z0-9_./-]+`' "$FEATURES_DOC" | tr -d '`' | sort -u); do
    [ -d "$p" ] || [ -f "$p" ] || [ -f "$p.ts" ] || [ -f "$p.tsx" ] || fail "$FEATURES_DOC 路径不存在：$p"
  done
  prefixes=$(grep -oE 'prefix="[^"]*"' backend/app/api/v1/__init__.py | sed 's/prefix="//;s/"//;s#^/##' | cut -d/ -f1 | sort -u)
  for seg in $(grep -oE '/api/v1/[a-z0-9-]+' "$FEATURES_DOC" | sed 's#/api/v1/##' | sort -u); do
    grep -qx "$seg" <<< "$prefixes" || fail "$FEATURES_DOC API 前缀不存在：/api/v1/$seg"
  done
  for d in $(grep -oE '`frontend/src/pages/[A-Za-z0-9_-]+`' "$FEATURES_DOC" | tr -d '`' | sed 's#frontend/src/pages/##' | sort -u); do
    grep -rq "@/pages/$d\"" frontend/src/app/router/ || fail "页面 $d 未被 app/router/ 引用"
  done
  [ "$bad_cnt" = 0 ] && ok "所有代码入口均存在且被路由引用"
else warn "无 $FEATURES_DOC"; fi
sec 4 "门禁矩阵 ↔ CI job"
if [ -f ".github/workflows/ci.yml" ] && [ -f "$TESTING_DOC" ]; then
  for job in $(awk '/^jobs:/{f=1;next} f && /^  [a-z0-9-]+:$/{gsub(/[: ]/,"");print}' .github/workflows/ci.yml); do
    grep -q "$job" "$TESTING_DOC" || fail "CI job \`$job\` 未登记到 $TESTING_DOC"
  done
  [ "$bad_cnt" = 0 ] && ok "ci.yml 的 job 全部已登记"
else warn "缺 ci.yml 或 $TESTING_DOC"; fi
sec 5 "端口 ↔ compose"
if [ -f docker-compose.yml ] && [ -f "$DEPLOY_DOC" ]; then
  for port in $(grep -oE '"[0-9.:]+:[0-9]+"' docker-compose.yml | tr -d '"' | awk -F: '{print $(NF-1)}' | sort -u); do
    [ "$port" = "80" ] && continue
    grep -qE "[:（(]$port|$port" "$DEPLOY_DOC" || fail "compose 端口 $port 未出现在 $DEPLOY_DOC"
  done
  [ "$bad_cnt" = 0 ] && ok "compose 宿主机端口全部已登记"
else warn "缺 docker-compose.yml 或 $DEPLOY_DOC"; fi
sec 6 "plans 头部（新计划）"
NEW_PLAN_FROM="2026-09-23"
if [ -d plans ]; then
  for f in plans/*.md; do
    base=$(basename "$f"); [[ "$base" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}- ]] && [[ ! "${base:0:10}" < "$NEW_PLAN_FROM" ]] || continue
    for k in status scope touches updated next-action; do grep -qE "^$k:" "$f" || fail "$f 缺头部 \`$k:\`"; done
  done
  [ "$bad_cnt" = 0 ] && ok "新计划（≥${NEW_PLAN_FROM}）头部齐全"
fi
sec 7 "文档引用的脚本"
for ref in $(grep -rhoE '[A-Za-z0-9_./-]*scripts/[A-Za-z0-9_.-]+\.(sh|py)' docs --include='*.md' \
  --exclude='Changelog.md' --exclude-dir='decisions' --exclude-dir='design' --exclude-dir='references' --exclude-dir='archive' | sort -u); do
  norm=$(printf '%s' "$ref" | sed 's#^\(\.\./\)*##'); [ -z "$norm" ] && norm="$ref"; found=0
  for cand in "$norm" "backend/$norm" "frontend/$norm" "auth-service/$norm" "forward-auth/$norm"; do [ -f "$cand" ] && { found=1; break; }; done
  [ "$found" = 1 ] || fail "docs/** 引用了不存在的脚本：$ref"
done
[ "$bad_cnt" = 0 ] && ok "docs/** 引用的脚本全部存在"; bad_cnt=0
for s in $(grep -rhoE 'npm run [A-Za-z0-9:_.-]+' docs --include='*.md' | awk '{print $3}' | sort -u); do
  grep -qE "\"$s\":" frontend/package.json || fail "docs/** 引用了不存在的 npm script：$s"
done
[ "$bad_cnt" = 0 ] && ok "docs/** 引用的 npm script 均已声明"
sec 8 "口径一致（QUEUES / compose 服务名）"
ARCH_DOC="docs/architecture/backend/ARCHITECTURE.md"
if [ -f "$ARCH_DOC" ]; then
  for q in $(sed -n '/^QUEUES/,/^}/p' backend/app/core/mq.py | grep -oE '"[a-z_.]+":' | tr -d '":' | sort -u); do
    grep -q "\`$q\`" "$ARCH_DOC" || fail "队列 \`$q\` 未登记到 $ARCH_DOC"
  done
  [ "$bad_cnt" = 0 ] && ok "QUEUES 全部已登记"
else warn "无 $ARCH_DOC"; fi
bad_cnt=0
if [ -f docs/ARCHITECTURE.md ]; then
  for svc in $(awk '/^services:/{f=1;next} f && /^[a-z]/{f=0} f && /^  [a-z0-9_-]+:$/{gsub(/[: ]/,"");print}' docker-compose.yml); do
    grep -qw "$svc" docs/ARCHITECTURE.md || fail "compose 服务 \`$svc\` 未出现在 docs/ARCHITECTURE.md"
  done
  [ "$bad_cnt" = 0 ] && ok "compose 服务名全部已登记"
fi
sec 9 "e2e 术语消歧（告警）"
E2E_SCOPE="docs/index.md docs/overview.md docs/features.md docs/evolution.md docs/ARCHITECTURE.md docs/deployment docs/testing/index.md docs/decisions docs/architecture"
amb=$(grep -rniE '(^|[^A-Za-z])e2e' $E2E_SCOPE --include='*.md' | grep -vE '后端|前端|Playwright|playwright|marker|spec' | grep -vE 'e2e[-/`]|[-/`]e2e' | grep -vE 'docs/testing/index.md|docs/decisions/0007' || true)
[ -n "$amb" ] && { warn "以下位置裸用 e2e："; printf '%s\n' "$amb" | head -8; } || ok "无裸用 e2e 的位置"
sec 10 "无空文件（docs/ · plans/）"
empty=$(find docs plans -type f -size 0 ! -name '.gitkeep' | sort)
[ -n "$empty" ] && { fail "存在空文件："; printf '%s\n' "$empty" | sed 's/^/    /'; } || ok "docs/ 与 plans/ 无空文件"
sec 11 "前端架构权威路由"
if [ -f docs/index.md ]; then
  grep -q 'architecture/frontend/ARCHITECTURE.md' docs/index.md || fail "docs/index.md 未指向 architecture/frontend/ARCHITECTURE.md"
  row=$(grep -E '\| 改前端' docs/index.md | head -1 || true)
  [ -n "$row" ] && [[ "$(printf '%s' "$row" | awk -F'|' '{print $3}')" == *frontend-architecture.md* ]] && fail "docs/index.md「先读」列仍含 frontend-architecture.md"
fi
[ "$bad_cnt" = 0 ] && ok "改前端任务指向当前态架构文档"
sec 12 "敏感串守卫（本地清单）"
PATFILE="${STOCKBOT_SENSITIVE_PATTERNS:-$HOME/.stock-bot/sensitive-patterns.txt}"
if [ ! -f "$PATFILE" ]; then warn "无本地敏感串清单 $PATFILE"
else
  git ls-files --error-unmatch "$PATFILE" >/dev/null 2>&1 && fail "敏感串清单被纳入版本控制：$PATFILE"
  hits=$(git grep --cached -I -i -n -f "$PATFILE" -- . 2>/dev/null || true)
  [ -n "$hits" ] && { fail "暂存内容命中本地敏感串清单："; printf '%s\n' "$hits" | awk -F: '{print "      "$1":"$2}' | sort -u | head -20; } || ok "未命中敏感串清单（$(grep -cve '^$' "$PATFILE") 条）"
fi
sec 13 "compose 静默丢弃键"
SILENT_KEYS="${SILENT_KEYS:-mem_swappiness}"
for k in $SILENT_KEYS; do
  hits=$(grep -rnE "^[[:space:]]*${k}[[:space:]]*:" docker-compose*.yml 2>/dev/null || true)
  [ -n "$hits" ] && { fail "docker-compose*.yml 含静默丢弃键 \`${k}\`："; printf '%s\n' "$hits" | awk -F: '{print "      "$1":"$2}' | head -5; }
done
[ "$bad_cnt" = 0 ] && ok "无静默丢弃键（${SILENT_KEYS}）"
echo; [ "$fails" -eq 0 ] && { echo "✔ doc_gate 通过（告警 $WARNS 项）"; exit 0; }
echo "✘ doc_gate 失败：$fails 项未通过（告警 $WARNS 项）"; exit 1
