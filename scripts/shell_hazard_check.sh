#!/usr/bin/env bash
# shell 写法陷阱检查（只查 scripts/*.sh）
set -uo pipefail
cd "$(dirname "$0")/.."
fails=0
FILES=$(find scripts -maxdepth 1 -name '*.sh' ! -name 'shell_hazard_check.sh' | sort)
[ -z "$FILES" ] && { echo "  （无 scripts/*.sh）"; exit 0; }
check() {
  local hits; hits=$(grep -nE "$2" $FILES 2>/dev/null | grep -vE "^[^:]+:[0-9]+:[[:space:]]*#" || true)
  [ -n "$hits" ] && { echo "  ✘ $1"; printf '%s\n' "$hits" | sed 's/^/      /'; fails=$((fails + 1)); } || true
}
echo "== shell 陷阱检查 =="
check "管道末尾用 grep -q（pipefail 下 SIGPIPE 静默失效）→ 改用 here-string" '\|[[:space:]]*grep[[:space:]]+-[a-z]*q'
check "declare -A（macOS bash 3.2 不支持）→ 改用 case 或平行数组" 'declare[[:space:]]+-A'
check "timeout（GNU 专有）→ 用原生超时参数" '(^|[^a-zA-Z_])timeout[[:space:]]'
check "cat -A（BSD cat 不支持）→ 用 sed -n l 或 python" 'cat[[:space:]]+-A'
[ "$fails" -eq 0 ] && { echo "  ✔ 未发现已知 shell 陷阱（4 项）"; exit 0; }
echo "✘ shell 陷阱检查失败：$fails 项"; exit 1
