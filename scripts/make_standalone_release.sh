#!/usr/bin/env bash
# ============================================================
# 组装「免 clone 本地部署」tarball（standalone 包）。
#
# CD 在 v* tag 时调用（.github/workflows/cd.yml），产物挂到该版 GitHub Release；
# 本地也可手工跑：bash scripts/make_standalone_release.sh 0.0.13
#
# 设计：包 = 仓库最小子集的原样拷贝（compose 两件套 + gateway 配置 + SW 分类
# XLS + backend/.env 模板）+ 预写 .env（IMAGE_TAG 定死）。**不做任何内容变换**
# ——单一真相源在仓库文件本身，避免第二份漂移的 compose 源。
# 用户解压后 `docker compose pull && docker compose up -d --no-build` 即可。
# ============================================================
set -euo pipefail
cd "$(dirname "$0")/.."

ver="${1:?用法: $0 <X.Y.Z>（不带 v，如 0.0.13）}"
case "$ver" in
  v*) echo "版本号不要带 v 前缀（镜像 tag 规则：git tag vX.Y.Z → IMAGE_TAG=X.Y.Z）" >&2; exit 2 ;;
esac
[[ "$ver" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "版本号格式应为 X.Y.Z，得到: $ver" >&2; exit 2; }

# —— 依赖文件先验（缺一个都打包出半残包）——
for f in docker-compose.yml docker-compose.ghcr.yml \
         gateway/traefik.yml gateway/dynamic/middlewares.yml \
         backend/.env.example; do
  [ -f "$f" ] || { echo "缺少 $f（须在仓库根运行）" >&2; exit 2; }
done
[ -d docs/references/sw/SwClass ] || { echo "缺少 docs/references/sw/SwClass/" >&2; exit 2; }

stage="dist/stock-bot-standalone-$ver"
out="dist/stock-bot-standalone-$ver.tar.gz"
rm -rf "$stage" "$out"
mkdir -p "$stage"/{data,gateway/dynamic,docs/references/sw,backend}
# 1) compose 两件套：overlay 已含 :127.0.0.1:9080 与 bootstrap-admin（密码必填，无默认值）。
#    overlay 改名为 docker-compose.override.yml —— compose 会**自动叠加**该文件，
#    用户裸跑 `docker compose up/pull/logs` 即可，无需 -f 两件套（包内没有本地
#    override 的冲突场景：那是仓库开发目录才可能发生的事）。
cp docker-compose.yml "$stage/"
cp docker-compose.ghcr.yml "$stage/docker-compose.override.yml"

# 2) gateway 静态/动态配置（gateway 服务的 bind mount 源）
cp gateway/traefik.yml "$stage/gateway/"
cp gateway/dynamic/middlewares.yml "$stage/gateway/dynamic/"

# 3) SW 分类 XLS：standalone 形态的首次 bootstrap 数据源
#    （backend 镜像内另有 data/sw_seed.sql 兜底，见 sw_industry_service.py 的优先级）
cp -R docs/references/sw/SwClass "$stage/docs/references/sw/"

# 4) backend/.env 模板（可选 TUSHARE_TOKEN；compose 的 environment 会覆盖其中的 DB/Redis 键）
cp backend/.env.example "$stage/backend/"

# 5) data/ 占位：避免 docker 以 root 自动新建该 bind 目录
touch "$stage/data/.gitkeep"

# 6) .env：定死镜像版本（compose 自动读取，用户无需在命令行传 IMAGE_TAG）
cat > "$stage/.env" <<EOF
# stock-bot standalone ${ver} —— 由 scripts/make_standalone_release.sh 生成
IMAGE_TAG=${ver}

# 必填：管理员 admin 的初始密码（compose 缺省会直接报错；首登仍强制改密）
# 例：ADMIN_BOOTSTRAP_PASSWORD=\$(openssl rand -base64 18 2>/dev/null || echo '<强密码>')
ADMIN_BOOTSTRAP_PASSWORD=
EOF

# 7) 包内 README（对用户的全部要求：装好 Docker）
sed "s/__VER__/$ver/g" > "$stage/README.md" <<'EOF'
# stock-bot 本地部署包 v__VER__

只要 Docker（≥24 + Compose **≥ 2.24**），不需要 Node/Python/源码。三步起栈：

```bash
# 1. 首次启动前必须填管理员密码（缺失时 compose 直接报错，没有默认口令）
#    编辑 .env，把 ADMIN_BOOTSTRAP_PASSWORD= 补成强密码
# 2. 校验下载包（Release 附带 .sha256；macOS 用 shasum -a 256 -c）
sha256sum -c stock-bot-standalone-__VER__.tar.gz.sha256
# 3. 起栈
docker compose pull
docker compose up -d --no-build
# 打开 http://localhost:9080（仅本机；overlay 绑定 127.0.0.1）
```

- 登录 **admin / 你在 `.env` 填的密码**（首登强制改密）
- `bootstrap_admin` / `migrate` / `migrate_auth` 一次性容器 `Exited (0)` 是正常态
- 抓真实行情（可选）：`cp backend/.env.example backend/.env` 填 `TUSHARE_TOKEN`，重跑上面的 up
- ghcr.io 直连慢（国内常见）：改走南大镜像站，命令见仓库文档 `docs/deployment/first-run.md` 路线 A 的 A6 节
  （https://github.com/zuixi/stock-bot）
- 升级：下载新版部署包解压到新目录，把旧目录的 `data/`（JSONL 留档）拷过来再 up；
  数据库/缓存数据在固定名字的 Docker 卷里，自动续用
- 停止 `docker compose down`；日志 `docker compose logs -f api`

EOF

tar -C dist -czf "$out" "stock-bot-standalone-$ver"
if command -v sha256sum >/dev/null; then
  ( cd dist && sha256sum "stock-bot-standalone-$ver.tar.gz" > "stock-bot-standalone-$ver.tar.gz.sha256" )
else
  ( cd dist && shasum -a 256 "stock-bot-standalone-$ver.tar.gz" > "stock-bot-standalone-$ver.tar.gz.sha256" )
fi
echo "OK: $out ($(du -h "$out" | cut -f1)) + $out.sha256"

# 本地自测（解包后裸 compose 应渲染出 ghcr 镜像 / 9080 / bootstrap-admin）：
#   bash scripts/make_standalone_release.sh 0.0.13
#   tar -xzf dist/stock-bot-standalone-0.0.13.tar.gz -C /tmp && cd /tmp/stock-bot-standalone-0.0.13
#   docker compose config | grep -E 'ghcr.io|9080|bootstrap' | head
