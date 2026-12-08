#!/usr/bin/env bash
# 恢复演练：最新备份恢复到临时库 → 冒烟 SQL → 输出 RTO → 清理。
set -euo pipefail
COMPOSE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="${1:-$COMPOSE_DIR/backups}"; DRILL_DB="stock_bot_drill"; START="$(date +%s)"
cd "$COMPOSE_DIR"; PSQL=(docker compose exec -T postgres psql -U postgres)
LATEST="$(ls -1t "$SRC"/stock_bot_*.dump 2>/dev/null | grep -v auth | head -1 || true)"
[[ -n "$LATEST" ]] || { echo "✘ $SRC 下无 stock_bot_*.dump" >&2; exit 1; }
echo "→ drill source: $LATEST"
"${PSQL[@]}" -d postgres -c "DROP DATABASE IF EXISTS $DRILL_DB;" >/dev/null
"${PSQL[@]}" -d postgres -c "CREATE DATABASE $DRILL_DB OWNER stock_user;" >/dev/null
docker compose exec -T postgres pg_restore -U postgres -d "$DRILL_DB" --no-owner --no-privileges <"$LATEST"
"${PSQL[@]}" -d "$DRILL_DB" -P pager=off -c "SELECT 'stocks' AS check, count(*) AS rows FROM stocks UNION ALL SELECT 'daily_quotes', count(*) FROM daily_quotes UNION ALL SELECT 'alembic_version', count(*) FROM alembic_version;"
"${PSQL[@]}" -d "$DRILL_DB" -P pager=off -c "SELECT max(trade_date) AS latest_quote FROM daily_quotes;"
"${PSQL[@]}" -d postgres -c "DROP DATABASE $DRILL_DB;" >/dev/null
echo "✔ restore drill passed — RTO = $(($(date +%s) - START))s"
