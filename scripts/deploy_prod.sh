#!/usr/bin/env bash
# stock-bot 生产升级 SOP（经 stdin 执行：ssh ss 'bash -s -- X.Y.Z <commit>' < scripts/deploy_prod.sh）
set -euo pipefail
MIRROR="ghcr.nju.edu.cn/zuixi/stock-bot"; UPSTREAM="ghcr.io/zuixi/stock-bot"
IMAGES=(backend frontend auth-service forward-auth)
CONTAINERS=(backend_api worker scheduler frontend auth_service forward_auth)
STACK="${STACK_DIR:-$HOME/stock-bot}"; COMPOSE=(-f docker-compose.yml -f docker-compose.prod.yml)
BACKUP_DIR="${BACKUP_DIR:-$HOME/backup}"; MIN_FREE_GB=3
die()  { printf '\n✘ %b\n' "$*" >&2; exit 1; }
step() { printf '\n=== %s ===\n' "$*"; }
prev_ver() { local img; img=$(docker inspect backend_api --format '{{.Config.Image}}' 2>/dev/null || true); printf '%s' "${img##*:}"; }
trap 'printf "\n✘ 升级中断。回滚：cd %s && IMAGE_TAG=%s docker compose %s up -d --no-build\n" "$STACK" "$(prev_ver)" "${COMPOSE[*]}" >&2; exit 1' ERR
CHECK=0
case "${1:-}" in ""|-h|--help) echo "用法：bash -s -- X.Y.Z <expect-commit> | --check"; exit 0 ;; --check) CHECK=1 ;; *) VERSION="$1" ;; esac
if [ "$CHECK" -eq 0 ]; then
  EXPECT_COMMIT="${2:-}"
  case "$VERSION" in main|latest|0.0) die "拒绝浮动 tag '$VERSION'" ;; *[!0-9.]*|.*|*.) die "版本号非法：'$VERSION'" ;; esac
  [ "$(printf '%s' "$VERSION" | awk -F. '{print NF}')" = 3 ] || die "版本号应为 X.Y.Z：'$VERSION'"
  [ -n "$EXPECT_COMMIT" ] || die "缺 expect-commit（git rev-parse v$VERSION^{commit}）"
  case "$EXPECT_COMMIT" in *[!0-9a-f]*) die "expect-commit 须为 hex sha" ;; esac
  [ "${#EXPECT_COMMIT}" -ge 7 ] || die "expect-commit 至少 7 位"
fi
step "预检"
[ -d "$STACK" ] || die "找不到 $STACK"; cd "$STACK"
for f in docker-compose.yml docker-compose.prod.yml; do [ -f "$f" ] || die "缺 $f"; done
free_gb=$(df -Pk / | awk 'NR==2{printf "%d", $4/1048576}')
echo "磁盘可用：${free_gb}G"; [ "$free_gb" -ge "$MIN_FREE_GB" ] || die "磁盘不足 ${MIN_FREE_GB}G"
inflight=$(pgrep -af '[d]ocker.co[m]pose.*pull|[d]ocker pu[l]l' || true)
[ -z "$inflight" ] || die "检测到在跑的 pull，请先按 PID kill：\n$inflight"
if [ "$CHECK" -eq 1 ]; then
  step "当前状态（只读）"; docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}' | sort
  for pair in "backend backend_api" "auth auth_service"; do set -- $pair
    printf '%-8s: %s (heads: %s)\n' "$1" "$(docker exec "$2" alembic current 2>/dev/null | tail -1)" "$(docker exec "$2" alembic heads 2>/dev/null | tail -1)"
  done
  docker exec backend_api python -c 'import json,urllib.request as u;print(json.load(u.urlopen("http://localhost:8000/health")))'
  exit 0
fi
step "备份并验读"; ts=$(date +%Y%m%d-%H%M); mkdir -p "$BACKUP_DIR"
dump_and_verify() {
  local f="$BACKUP_DIR/$3-$ts.dump"
  docker exec "$1" pg_dump -U "$2" -d "$3" -Fc > "$f"
  docker exec -i postgres pg_restore -l < "$f" > /dev/null || die "备份 $f 不可读"
  printf '  ✔ %s (%s)\n' "$f" "$(du -h "$f" | cut -f1)"
}
dump_and_verify postgres stock_user stock_bot
dump_and_verify auth_db auth_user stock_bot_auth
for pat in 'stock_bot-*.dump' 'stock_bot_auth-*.dump'; do ls -t "$BACKUP_DIR"/$pat 2>/dev/null | tail -n +4 | xargs -r rm -f; done
step "拉取镜像 $VERSION"
for img in "${IMAGES[@]}"; do
  if docker pull "$MIRROR/$img:$VERSION"; then docker tag "$MIRROR/$img:$VERSION" "$UPSTREAM/$img:$VERSION"
  else printf '⚠ 镜像站无 %s:%s，回退直连 ghcr.io\n' "$img" "$VERSION"; docker pull "$UPSTREAM/$img:$VERSION"; fi
done
step "校验 OCI label"; revision=""
for img in "${IMAGES[@]}"; do
  got_v=$(docker image inspect "$UPSTREAM/$img:$VERSION" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')
  got_r=$(docker image inspect "$UPSTREAM/$img:$VERSION" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')
  [ "$got_v" = "$VERSION" ] || die "$img version='$got_v' != '$VERSION'"
  case "$got_r" in "$EXPECT_COMMIT"*) ;; *) die "$img revision='$got_r' 不匹配 '$EXPECT_COMMIT'" ;; esac
  printf '  ✔ %-13s version=%s revision=%s\n' "$img" "$got_v" "${got_r:0:7}"; revision=$got_r
done
step "启动并收尾断言"
IMAGE_TAG="$VERSION" docker compose "${COMPOSE[@]}" up -d --no-build
for c in "${CONTAINERS[@]}"; do
  img=$(docker inspect "$c" --format '{{.Config.Image}}')
  case "$img" in *":$VERSION") printf '  ✔ %-13s %s\n' "$c" "${img##*/}" ;; *) die "$c 仍在跑 $img" ;; esac
done
for pair in "backend_api stock_bot" "auth_service stock_bot_auth"; do set -- $pair
  cur=$(docker exec "$1" alembic current 2>/dev/null | tail -1); head=$(docker exec "$1" alembic heads 2>/dev/null | tail -1)
  [ "$cur" = "$head" ] || die "$2 迁移未到 head：current=$cur heads=$head"
  printf '  ✔ %-13s alembic == head (%s)\n' "$2" "$cur"
done
read -r hv hc <<< "$(docker exec backend_api python -c 'import json,urllib.request as u;d=json.load(u.urlopen("http://localhost:8000/health"));print(d.get("version"),d.get("commit"))')"
[ "$hv" = "v$VERSION" ] && [ "$hc" = "$revision" ] || die "/health 校验失败：v=$hv c=$hc"
case "$hc" in "$EXPECT_COMMIT"*) ;; *) die "/health commit=$hc 不匹配 '$EXPECT_COMMIT'" ;; esac
printf '  ✔ /health version=%s commit=%s\n' "$hv" "${hc:0:7}"
for c in "${CONTAINERS[@]}"; do
  n=$(docker logs --since 5m "$c" 2>&1 | grep -icE 'traceback|critical|error' || true)
  [ "$n" -gt 0 ] && printf '  ⚠ %s: %s 条错误日志\n' "$c" "$n"
done
printf '\n✔ %s 部署完成（备份：%s/*-%s.dump）\n' "$VERSION" "$BACKUP_DIR" "$ts"
