# 首次运行（Day 1）

两条路线到「栈起来 + 看见行情」：**路线 A 免构建**（ghcr 发布镜像，只运行不改代码）·
**路线 B 源码构建**（要改代码）。细节与排障见 [`index.md`](./index.md) · [`local-dev.md`](./local-dev.md)。

## 路线 A：免构建起栈（ghcr 发布镜像）

适用：只运行不改代码、换机器、或本机没有 npm·uv 构建链。全部服务用 CI 发布镜像，本机只要有 Docker。

### A1. 前提与版本选择

- Docker ≥ 24、Compose **≥ 2.24**（overlay 用了 `!override` 与 `env_file.required`；旧版 V2 会解析失败）；**不需要** Node/Python/npm/uv
- 本机 **9080** 端口空闲（gateway 宿主机端口，见 [`index.md` 权威表](./index.md#服务与端口权威表)）
- 选版本：https://github.com/zuixi/stock-bot/tags —— git tag `vX.Y.Z` 对应镜像 tag `X.Y.Z`（去 `v` 前缀）。下文以 `v0.0.13` / `IMAGE_TAG=0.0.13` 为例

### A2. 获取部署物（二选一）

**方式一：standalone 部署包（免 clone，纯运行用户）**——CD 发 tag 时组装并挂到 GitHub
Release（`scripts/make_standalone_release.sh`：仓库最小子集原样拷贝，overlay 改名
`docker-compose.override.yml` 由 compose 自动叠加，`.env` 预写好版本号）：

```bash
curl -fLO https://github.com/zuixi/stock-bot/releases/download/v0.0.13/stock-bot-standalone-0.0.13.tar.gz
tar xzf stock-bot-standalone-0.0.13.tar.gz && cd stock-bot-standalone-0.0.13
```

国内下载慢可用镜像代理，但**必须**核对 Release 附带的 `.sha256`（第三方代理不可信）：

```bash
curl -fLO https://github.com/zuixi/stock-bot/releases/download/v0.0.13/stock-bot-standalone-0.0.13.tar.gz.sha256
sha256sum -c stock-bot-standalone-0.0.13.tar.gz.sha256   # macOS: shasum -a 256 -c …
```

此形态后续命令可**裸跑** `docker compose …`——无需 `-f` 两件套与 `IMAGE_TAG=` 前缀。

**方式二：git clone（要跟仓库走 / 顺便看代码）**——overlay 不是独立文件：base compose、
`gateway/` 配置、bind mount 源（`docs/references/sw/SwClass`、`data/`）都从仓库来：

```bash
git clone --depth 1 --branch v0.0.13 https://github.com/zuixi/stock-bot.git
cd stock-bot
```

### A3. 拉镜像并启动

```bash
# 首次启动前必须设置管理员初始密码：仓库不再内置默认口令，缺失时 compose 直接报错。
# 两种获取方式都把密码写进**根 .env**（compose 自动读取；不要只 export，后续每次 up 都要用）。
printf 'ADMIN_BOOTSTRAP_PASSWORD=%s\n' "$(openssl rand -base64 18)" >> .env
grep ADMIN_BOOTSTRAP_PASSWORD .env   # 记下这个密码，登录时用

# 方式一（部署包内，.env 已带版本号）：
docker compose pull && docker compose up -d --no-build

# 方式二（仓库内，显式叠加 overlay 并指定版本）：
IMAGE_TAG=0.0.13 docker compose -f docker-compose.yml -f docker-compose.ghcr.yml pull
IMAGE_TAG=0.0.13 docker compose -f docker-compose.yml -f docker-compose.ghcr.yml up -d --no-build
```

- `IMAGE_TAG` 必填：缺失时 compose 直接报错退出（防跑在浮动 tag 上）
- `--no-build` 不能省：合并后各应用服务的 `build:` 仍在，漏掉且未先 pull 会触发本地构建
- 基建镜像（postgres/redis/rabbitmq/traefik）走华为 SWR，国内快；应用镜像走 ghcr.io，直连极慢见 A6
- `bootstrap_admin` / `migrate` / `migrate_auth` 是一次性容器，`Exited (0)` 为正常态；重跑 `up` 幂等 no-op
- 以下各节命令按方式二写法给出；方式一（部署包）可省略 `-f …` 与 `IMAGE_TAG=` 前缀裸跑

### A4. 首登与验证

- 打开 **http://localhost:9080**（overlay 把网关从 :80 改到 :9080，避开常被占用的 80）
- 登录 **admin / 你在 A3 写入 `.env` 的密码** → 首登强制改密；仓库不提供默认口令，`ADMIN_BOOTSTRAP_PASSWORD` 缺失时 compose 会直接报错
- 免登录区块（行情页）直接可看；需登录的功能必须在网关下测（[ADR 0002](../decisions/0002-split-auth-service-and-forward-auth.md)）

```bash
docker compose -f docker-compose.yml -f docker-compose.ghcr.yml ps   # 应用服务全 healthy
# 运行版本自证：容器内 /health 回报 version/commit，应含 0.0.13
docker exec backend_api python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/health').read().decode())"
```

### A5. 抓真实行情（可选）

不配 token 栈照常起；采集任务需要数据源。`backend/.env` 是 api/worker/scheduler 的 `env_file`，改完重跑 `up` 生效：

```bash
cp backend/.env.example backend/.env   # 填 TUSHARE_TOKEN
IMAGE_TAG=0.0.13 docker compose -f docker-compose.yml -f docker-compose.ghcr.yml up -d --no-build
```

### A6. 排障与日常

**ghcr.io 直连慢（国内常见，blob CDN 实测 KB/s 级）**——走南大镜像站拉完 retag（镜像站 MB/s 级）。
镜像是**第三方重打包**：能直连 ghcr 时优先直连；用镜像站时把 retag 视为信任该镜像站，
不要把"能拉下来"当成来源证明（生产环境还应在拉取后跑一次漏洞扫描）：

```bash
for img in backend auth-service forward-auth frontend; do
  docker pull ghcr.nju.edu.cn/zuixi/stock-bot/$img:0.0.13
  docker tag  ghcr.nju.edu.cn/zuixi/stock-bot/$img:0.0.13 ghcr.io/zuixi/stock-bot/$img:0.0.13
done
# 镜像已在本地，跳过 pull 直接 up（IMAGE_TAG 仍必填）
IMAGE_TAG=0.0.13 docker compose -f docker-compose.yml -f docker-compose.ghcr.yml up -d --no-build
```

**忘记改后的密码**：没有默认口令可回落。下面这条命令会**清空整个 auth 库**
（所有用户/角色/会话，不只 admin），仅限单用户本地实例；多用户实例请先备份 auth 卷，
或直接从备份恢复。行情数据卷不受影响。

```bash
docker compose -f docker-compose.yml -f docker-compose.ghcr.yml down
docker volume rm stock_bot_wt_p7_auth_postgres_data
IMAGE_TAG=0.0.13 docker compose -f docker-compose.yml -f docker-compose.ghcr.yml up -d --no-build
# 空库重建 admin，密码仍是根 .env 里的 ADMIN_BOOTSTRAP_PASSWORD
```

**停止 / 日志 / 升级**：

```bash
C="docker compose -f docker-compose.yml -f docker-compose.ghcr.yml"
$C down         # 停（数据卷保留）
$C logs -f api  # 日志
# 升级到 X.Y.Z：切到对应 tag 重拉；迁移容器自动跑 alembic（单向，介意先备份卷）
git fetch --depth 1 origin tag vX.Y.Z && git checkout vX.Y.Z
IMAGE_TAG=X.Y.Z $C pull && IMAGE_TAG=X.Y.Z $C up -d --no-build
```

## 路线 B：源码构建起栈（要改代码）

### 前提

- Docker ≥ 24、Compose V2
- Node.js ≥ 22（预构建前端时需要）
- 约 30–45 分钟（含首次镜像构建）

### 步骤

#### 1. 环境变量（两个文件，勿混用）

```bash
cp .env.docker.example .env
cp backend/.env.example backend/.env
```

在 `backend/.env` 填入真实 `TUSHARE_TOKEN`。根目录 `.env` 与 `backend/.env` 分工见 [`index.md`「环境变量配置」](./index.md#环境变量配置)。

#### 2. 预构建前端（网络受限或首次 compose 必做）

Dockerfile 的 `runtime` 阶段只打包 `dist/`：

```bash
cd frontend && npm ci && npm run build && cd ..
```

#### 3. 启动全栈

```bash
docker compose up -d --build
docker compose ps
```

端口与 URL 以 [`index.md` 权威表](./index.md) 为准；行情台通常经网关 **http://localhost**（不是直连 `:8000`）。

#### 4. 验证页面

- 打开 **http://localhost** → 行情相关页面可加载（免登录区块）
- 需登录功能（自选等）须在网关下测，见 [ADR 0002](../decisions/0002-split-auth-service-and-forward-auth.md)

#### 5. 本地快检

```bash
bash scripts/self_review.sh
```

有 backend 改动且环境就绪时再跑：

```bash
bash scripts/self_review.sh --full
```

（`--full` 会清空 `TUSHARE_TOKEN` 跑 pytest，与 CI 口径一致。）

## 首日建议不读

- `plans/*.md` **正文**（状态只看 [`plans/index.md`](../../plans/index.md)；`unverified` 勿当规格）
- [`frontend-architecture.md`](../frontend-architecture.md)（已迁移，见 [`authority.md`](../authority.md)）
- 根目录 `src/`、`tests/`（早期 CLI 遗留）

## 下一步

| 我想 | 去 |
|---|---|
| 按任务找文档 | [`../index.md`](../index.md) |
| 改代码前的约束 | [`AGENTS.md`](../../AGENTS.md)（仓库根） |
| 功能在哪 | [`../features.md`](../features.md) |
