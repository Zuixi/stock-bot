#!/usr/bin/env bash
# CPU 基准套件（Tier 1 门禁）：bash scripts/bench.sh [--save-baseline|--quick|--allow-added]
set -euo pipefail
cd "$(dirname "$0")/.."; ROOT="$(pwd)"
BASELINE="${BENCH_BASELINE:-$ROOT/benchmarks/baseline.json}"
CURRENT="${BENCH_CURRENT:-$ROOT/benchmarks/last.json}"
THRESHOLD="${BENCH_THRESHOLD:-0.12}"
MODE=gate; ALLOW_ADDED=0
for arg in "$@"; do case "$arg" in --save-baseline) MODE=save ;; --quick) MODE=quick ;; --allow-added) ALLOW_ADDED=1 ;; esac; done
empty_json='{"benchmarks": [], "created_at": "", "commit_count": 0}'
if [ ! -d "$ROOT/backend/tests/benchmarks" ]; then
  mkdir -p "$ROOT/benchmarks"; echo "$empty_json" > "$CURRENT"
  [ "$MODE" = save ] && cp "$CURRENT" "$BASELINE"; exit 0
fi
ARGS=(tests/benchmarks -m bench --no-cov --benchmark-disable-gc --benchmark-warmup=on -q)
[ "$MODE" = quick ] && ARGS+=(--benchmark-min-rounds=3)
echo "== CPU 基准套件（mode=$MODE, threshold=${THRESHOLD}）=="
(cd backend && uv run pytest "${ARGS[@]}" --benchmark-json="$CURRENT")
[ -s "$CURRENT" ] || echo "$empty_json" > "$CURRENT"
case "$MODE" in
  quick) echo "✔ quick 冒烟完成"; exit 0 ;;
  save)  mkdir -p "$ROOT/benchmarks"; cp "$CURRENT" "$BASELINE"; echo "✔ 基线已刷新"; exit 0 ;;
esac
[ -f "$BASELINE" ] || { echo "✘ 缺少基线 $BASELINE" >&2; exit 1; }
EXTRA=(); [ "$ALLOW_ADDED" = 1 ] && EXTRA+=(--allow-added)
(cd backend && uv run python "$ROOT/scripts/bench_compare.py" "$BASELINE" "$CURRENT" --threshold "$THRESHOLD" ${EXTRA[@]+"${EXTRA[@]}"})
