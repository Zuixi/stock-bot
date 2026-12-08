# 涨停/跌停生命周期作战台 — 架构契约（P1–P5）

Owner: main agent（我）；实现：pi worker；验收：我。
所有任务规格从这里派生。**任何 pi 实现与此文冲突 → 以本文为准，实现返工。**

> 状态（2026-12）：P1–P5 均已落地（读面/页面/e2e 见 §4 实际文件名）。跌停方向的数据依赖
> `backend/scripts/backfill_limit_down.py` 手工回补；未回补时 `direction=down` 返回
> `degraded_reason=no_fact_rows`，属预期而非故障。周期调度尚未注册（见文末）。

## 0. 范围

| 阶段 | 交付 | 状态 |
|---|---|---|
| P1 | 封板质量（seal_time / 封单比 / break_count）入读面 + 预设排序 | 已完成 |
| P2 | 生命周期 episode 引擎 + 今日异动流（默认视图） | 已完成 |
| P3 | 前瞻概率：按封板时间 × 板高分桶的次日溢价/晋级率 | 已完成 |
| P4 | 我的关注（自选）+ 盘中态 + 异动高亮 | 已完成 |
| P5 | 跌停事实表（物化 + 回补）+ direction=down 复用同一引擎 | 已完成（回补需手工跑） |

已有基础（不要重写）：`market_limit_up_stock_daily`（261 日 / 43,917 行）、`stock_price_limits`（含 `down_limit`）、
`daily_basic_indicators.circ_mv`（全市场日频，单位**万元**）、`daily_quotes`。

## 1. 领域模型（direction-agnostic）

事实行统一形状（dict）：

```
trade_date: date, symbol: str, name: str,
is_lu: bool,          # 收盘封板（跌停方向 = 收盘跌停）
is_zb: bool,          # 炸板（跌停方向 = 跌停打开）
prev_is_lu: bool,     # 前一日封板（跌停方向 = 前一日跌停）
streak: int,
seal_time: str | None,      # HH:MM:SS；跌停方向恒 None
seal_fund: Decimal | None,  # 元；跌停方向恒 None
break_count: int | None,
circ_mv: Decimal | None,    # 流通市值（万元），来自 daily_basic_indicators
```

### 1.1 Episode（一轮生命周期）

- **hot day** = 该股在该交易日有一条事实行（事实表行集本身就是候选集）。
- **episode** = 该股 hot day 的极大连续段，**连续 = 交易日序号相邻**（`dates` 里的 index 差 1）。
  中间缺一个交易日即断成两轮。
- 字段：
  - `start_date` / `end_date`：首/末 hot 日
  - `days` = hot 日数（== 序号跨度）；`boards` = `is_lu` 行数；`broken_days` = `is_zb` 行数；
    `dropped_days` = `not is_lu and not is_zb and prev_is_lu` 行数
  - `max_streak` = `max(streak)` over `is_lu` 行（无 → 0）
  - `stage`（取末 hot 日）：`is_lu & streak>=2` → `"board"`；`is_lu & streak==1` → `"first"`；
    `is_zb` → `"broken"`；`prev_is_lu` → `"dropped"`；否则 `"silent"`
  - `still_hot` = `end_date == dates[-1]`
  - `age` = `end_date` 之后 `dates` 里的交易日数（still_hot → 0）
  - `seal_time_first` = `min(seal_time)` over `is_lu` 行（字符串 HH:MM:SS 直接比大小）；无 → None
  - `seal_fund_latest` = 最后一个 `is_lu` 行的 `seal_fund`；`seal_ratio_latest` = `seal_fund / (circ_mv*10000)`
    （任一为 None → None，**绝不填 0**）
  - `break_count_total` = 所有非 None `break_count` 之和；全 None → None

### 1.2 今日异动（movers，只看窗口最后一个交易日）

| group | 判据 | 排序 |
|---|---|---|
| `space` | `is_lu and streak>=4` | streak DESC, seal_time_first ASC, seal_ratio DESC |
| `promoted` | `is_lu and 2<=streak<=3` | 同上 |
| `first` | `is_lu and streak==1 and` 窗口内此前无 `is_lu` 行 | seal_time_first ASC（早=强）, seal_ratio DESC |
| `revived` | `is_lu and streak==1 and` 窗口内此前有 `is_lu` 行 | 同上 |
| `broken` | `is_zb` | seal_time_first ASC, symbol |
| `dropped` | `not is_lu and not is_zb and prev_is_lu` | 昨日 streak DESC, symbol |

None 值排序一律排最后。

### 1.3 预设排序 `sort`（生命周期列表）

- `hot`（默认）：**阶段名次**（board 0 / first 1 / broken 2 / dropped 3 / silent 4）→ `still_hot DESC`
  → `seal_time_first ASC (None last)` → `seal_ratio_latest DESC` → `max_streak DESC` → `symbol ASC`。
  阶段名次在封板质量之前：一只今天已断板的票（哪怕 09:25 封过板）不得排在"今天 3 连板"前面。
- `space`：`max_streak DESC, boards DESC, start_date DESC, symbol ASC`
- `fade`：`age DESC, max_streak DESC, symbol ASC`（退潮最久先看）
- `new`：`start_date DESC, boards DESC, symbol ASC`
全部确定性（末键 symbol）。

### 1.4 年龄分桶（`buckets`）

`age` → `0-3d` / `4-7d` / `8-15d` / `16-30d` / `31d+`，label 同理。计数在 stage 过滤后、limit 截断前。

### 1.5 前瞻概率（P3）

样本 = 某个 `is_lu` 事实行 d，且 `d` 的**下一个交易日** n 存在于窗口 `dates` 且 `daily_quotes` 有该股 n 日行情。
- `next_open_premium = (next_open - close_d) / close_d`
- `next_pct = (next_close - close_d) / close_d`
- `next_is_lu` = 该股 n 日事实 `is_lu`（n 日有行情、无事实行 → False，因为涨停股必有事实行；
  **n 日整日缺事实入库 → `None`（不可观测）**，不参与 `promotion_rate` 分母，
  并置 `degraded_reason="facts_gap"`——"没涨停"与"没入库"必须可区分）
- 封板时间桶：`早盘(<=10:00)` / `上午(<=11:30)` / `午后(<=14:00)` / `尾盘(>14:00)` / `未知(NULL)`
- 板高桶：`1板` / `2板` / `3板` / `≥4板`
- 指标：`n`、`open_win_rate`(=P(next_open_premium>0))、`avg_open_premium`、`avg_next_pct`、`promotion_rate`(=P(next_is_lu))
- **窗口自描述报被采样的天数**：服务多取 1 个交易日只为给最后一天提供"次日"，`window.samples == days`
  （不是 days+1），否则前端会读成"实际 > 请求"。
- `low_sample = n < 20`（前端必须弱化并标 n）
- 同时给 `overall`（全体样本）与 `cells`（封板桶 × 板高桶）

## 2. API 契约（全部新增；前缀 `/api/v1`）

### 2.1 `GET /market/limit-up/lifecycle`

参数：`days` 15/30/45/60/90（默认 45，ge=15 le=90）、`stage=all|first|board|broken|dropped`、
`min_boards` 1..10（默认 1）、`limit` 1..500（默认 200）、`sort=hot|space|fade|new`、`direction=up|down`（默认 up）。

```json
{
  "as_of": "2026-11-11",
  "direction": "up",
  "window": {"days": 45, "start": "2026-09-04", "end": "2026-11-11", "samples": 45},
  "total": 1234,
  "buckets": [{"key": "0-3d", "label": "0-3日", "count": 210}],
  "episodes": [{
    "episode_id": "600000:2026-10-28", "symbol": "600000", "name": "浦发银行",
    "start_date": "2026-10-28", "end_date": "2026-11-03", "days": 5, "boards": 4,
    "broken_days": 1, "dropped_days": 0, "max_streak": 3, "stage": "broken",
    "still_hot": true, "age": 0, "seal_time_first": "09:35:12", "seal_fund_latest": 123456789.0,
    "seal_ratio_latest": 0.0123, "break_count_total": 2
  }],
  "degraded_reason": null
}
```

`degraded_reason`: `no_fact_rows`（窗口无任何事实）| `facts_gap`（窗口内缺交易日事实）| null

### 2.2 `GET /market/limit-up/movers`

参数：`date`（缺省=事实表最近交易日）、`limit` 1..100（默认 40，**每组**上限）、`direction`、`mode=close|intraday`。

```json
{
  "as_of": "2026-11-11", "as_of_prev": "2026-11-10", "direction": "up",
  "source": "local_calc",
  "counts": {"space": 2, "promoted": 11, "first": 48, "revived": 6, "broken": 23, "dropped": 41},
  "groups": {"space": [{"symbol":"...","name":"...","streak":5,"seal_time":"09:31:00","seal_ratio":0.02,"boards":6,"age":0,"stage":"board"}], "promoted": [], "first": [], "revived": [], "broken": [], "dropped": []},
  "degraded_reason": null, "missing_dates": []
}
```

`mode=intraday`：今日态由东财涨停池构造（`source="eastmoney_intraday"`，不落库）；池不可用 →
回落收盘 + `intraday_fallback=true`。**盘中行没有历史窗口**，`groups` 只填 `space/promoted/first/broken`
（`revived`/`dropped` 需历史，盘中置空并 `degraded_reason="intraday_partial"`）。

### 2.3 `GET /market/limit-up/premium-stats`

参数：`days` 只接受 30/45/60/90/120/250（默认 120；枚举化以免任意取值把缓存键打爆）、`direction=up`（P3 只做 up；down 传 → 422）。

```json
{
  "as_of": "2026-11-11", "window": {"days":120,"start":"...","end":"...","samples":120},
  "seal_buckets": [{"key":"early","label":"早盘(≤10:00)"}],
  "board_buckets": [{"key":"b1","label":"1板"}],
  "overall": {"n": 3200, "open_win_rate": 0.58, "avg_open_premium": 0.021, "avg_next_pct": 0.012, "promotion_rate": 0.19, "low_sample": false},
  "cells": [{"seal_bucket":"early","board_bucket":"b1","n":420,"open_win_rate":0.63,"avg_open_premium":0.028,"avg_next_pct":0.015,"promotion_rate":0.17,"low_sample":false}],
  "degraded_reason": null
}
```

### 2.4 关注列表（需登录）

挂载在既有 `/watchlists` 路由下（`backend/app/api/v1/watchlists.py`；`/market-status` 必须声明在
`/{symbol}` 之前，否则会被当作 symbol 吞掉）：

- `GET /watchlists/market-status?mode=close|intraday` → `{items:[{symbol,name,note,status,streak,seal_time,seal_ratio,episode:{start_date,days,boards,max_streak,age,stage},changed,last_limit_up,is_lu}], source, degraded_reason, intraday_fallback}`
- `POST /watchlists` body `{symbol, note?}` → 201 + 该项
- `DELETE /watchlists/{symbol}` → 204
- `symbol` 必须存在于 `stocks` 表（不存在 → 404）；重复添加幂等（200）。

`episode` 的切段窗口是**市场交易日**（`trade_dates`，与 lifecycle 列表同源），不是"自选过滤后的事实日"；
否则缺事实的交易日会被当成窗口不存在，`age`/`still_hot` 会算错。

### 2.5 路由注册

新 router：`backend/app/api/v1/lifecycle.py`（prefix `/market/limit-up`，tags `market-data`）；
自选读面并入既有 `app/api/v1/watchlists.py`（prefix `/watchlists`）。由**主 agent** 在 `api/v1/__init__.py` 注册。

## 3. 前端契约

### 3.1 路由

`/market?tab=lifecycle`（既有行情页的 lifecycle 分区，非独立路由）：`src/pages/market/lifecycleSection.tsx`
挂载 `src/features/market/lifecycle/*`。从「热度股追踪」卡头与本分区互链。

### 3.2 页面结构（一屏决策，默认落在"今日异动"）

1. **今日异动流**（默认 Tab）
   - 顶部 chips：`空间板 2 / 晋级 11 / 首板 48 / 回归 6 / 炸板 23 / 断板 41`（点击过滤）
   - 行（40px）：`★ | 名称 代码 | 板数badge | 封板 09:31 | 封单 2.0% | L3板块 | 动作`
   - 排序由后端给；前端不重排
   - 每组先给 12 行 + "看全部 N 只"
2. **生命周期**
   - 窗口 Segmented `15D/30D/45D/60D/90D`；方向 Segmented `涨停/跌停`
   - stage chips + 预设排序 Segmented `今日最热/空间板/退潮中/新晋`
   - 表：`股票 | 板数 | 轮次(首板日·持续N日·年龄M日) | 封板 | 封单比 | 阶段` + 行点击开抽屉
   - 抽屉：单股时间轴（每 hot 日的 stage/streak/seal）+ 本轮汇总 + 关注按钮
3. **次日表现**（P3）：封板时间桶为行、板高为列的小矩阵，每格 `胜率 / 均值溢价 / n`；`low_sample` 弱化
4. **我的关注**（P4）：列表 + 今日异动高亮 + 盘中 30s 刷新 + 空态引导

### 3.3 UX 铁律

- 缺值三态可区分：`待盘后增强`（今日且未增强）/ `—`（历史缺失）/ 未封住（有事实但无障碍）
- 颜色不单独承载语义（数字/文字必须可读）
- 首帧不闪"暂无数据"（`loading && !data` 只渲染骨架）
- 每个 block 独立错误边界；390px 无页面级横向溢出（表格内部滚动）
- 数字格式：板数整数；封单比 `x.x%`；溢价 `±x.xx%`；时间 `HH:MM`

## 4. 文件归属（并行 disjoint）

| 任务 | 文件（只这些） |
|---|---|
| T1 lifecycle_core | `backend/app/services/lifecycle_core.py`, `backend/tests/test_lifecycle_core.py` |
| T2 repo 投影 | `backend/app/repositories/limit_up_repo.py` |
| T3 premium_stats | `backend/app/services/premium_stats_service.py`, `backend/tests/test_premium_stats.py` |
| T4 up 装配 | `backend/app/services/lifecycle_read_service.py`, `backend/app/schemas/lifecycle.py`, `backend/app/api/v1/lifecycle.py` |
| T5 跌停存储 | `backend/app/models/limit_down.py`, `backend/app/migrations/versions/<new>.py`, `backend/app/repositories/limit_down_repo.py` |
| T6 跌停回补 | `backend/scripts/backfill_limit_down.py` |
| T7 watchlist 后端 | `backend/app/models/watchlist.py`, `backend/app/repositories/watchlist_repo.py`, `backend/app/services/watchlist_service.py`, `backend/app/services/watchlist_market_service.py`, `backend/app/services/intraday_lifecycle.py`, `backend/app/schemas/watchlist.py`, `backend/app/api/v1/watchlists.py` |
| T8 前端 api | `frontend/src/shared/api/lifecycle.ts`, `frontend/src/shared/api/watchlist.ts`, `frontend/src/shared/api/watchlistMarket.ts` |
| T9 前端页面 | `frontend/src/pages/market/lifecycleSection.tsx` + `frontend/src/features/market/lifecycle/*` |
| T10 热度卡升级 → **2026-11-12 迁入 lifecycle/** | 原 `frontend/src/features/market/components/HeatStockMatrix.tsx/.css` → `frontend/src/features/market/lifecycle/HeatStockMatrix.tsx/.css`；轮次抽屉 `EpisodeDrawer.tsx/.css` |
| 集成（我） | `app/api/v1/__init__.py`, `app/models/__init__.py`, 路由/e2e/文档 |

## 5. 验收（我执行）

- `python -m pytest tests/test_lifecycle_core.py tests/test_premium_stats.py tests/test_limit_up_stock_history.py -q --no-cov`
- 真库 smoke：45 日 up，episode 数 >0，`still_hot` 与事实一致；90 日 <300ms
- 跌停：回补后逐日 `count(is_dt)` 与 `market_sentiment_daily.dt_count` 对齐
- `cd frontend && npx tsc --noEmit && npm run check:design && npm run check:routes && npm run build`
- Playwright：`e2e/lifecycle.spec.ts`（异动流/预设排序/抽屉/封板三态/关注）
- 视觉：真库 payload 截图，390px 无溢出

> 未做（已知缺口，另立任务）：跌停回补的周期调度（现仅 CLI）；跌停方向无封板质量指标
> （封板时间/封单比/炸板次数恒 `null`，属数据源限制）。
