#!/usr/bin/env bash
# 每日备份：业务库 + 认证库（pg_dump -Fc + sha256 + 14 天保留）。用法：bash scripts/backup_db.sh [目录]
set -euo pipefail
COMPOSE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${1:-$COMPOSE_DIR/backups}"; STAMP="$(date +%Y%m%d_%H%M%S)"; KEEP="${BACKUP_KEEP_DAYS:-14}"
mkdir -p "$DEST" && cd "$COMPOSE_DIR"
dump() {
  local f="$DEST/${4}_${STAMP}.dump"
  echo "→ dumping $1/$2 → $f"
  docker compose exec -T "$1" pg_dump -U "$3" -Fc "$2" >"$f"
  sha256sum "$f" >"$f.sha256" 2>/dev/null || shasum -a 256 "$f" >"$f.sha256"
  ls -lh "$f"
}
dump postgres stock_bot postgres stock_bot
dump auth-db stock_bot_auth postgres stock_bot_auth
find "$DEST" -type f \( -name '*.dump' -o -name '*.dump.sha256' \) -mtime +"$KEEP" -delete
( cd "$DEST" && ls -1t stock_bot_*.dump | head -1 | xargs -I{} sh -c 'shasum -a 256 -c {}.sha256 2>/dev/null || sha256sum -c {}.sha256' )
echo "✔ backup done: $DEST"
