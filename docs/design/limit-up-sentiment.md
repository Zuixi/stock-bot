# 连板梯队与市场情绪（limit-up-sentiment.md）

> 设计日期：2026-09-14。实施计划见 [plans/2026-09-14-limit-up-sentiment.md](../../plans/2026-09-14-limit-up-sentiment.md)。
> 本文是那份计划的 spec：所有口径、字段名、降级约定以本文为准，改名时两处同步修改。
> 数据源实测记录见 [data-source.md](./data-source.md) §七。

## 一、要解决的问题

现有行情中心能回答"哪个板块涨得多"（申万一级聚合、板块资金流），但回答不了短线用户真正看的三个问题：

1. **连板梯队**：今天几板到几板、每档有哪些票（空间板是谁）。
2. **三级细分板块的最高板**：申万 L3（346 个小类）里哪个细分最强的票在几板。
3. **昨日涨停股今日表现**：赚钱效应、晋级率、炸板率——即"情绪温度计"。

## 二、核心决策：本地 K 线自算为主干，第三方 Web 为增强

**决策 1：限价基准必须用 TuShare `stk_limit`，禁止用"ST/代码前缀推比例"。**

实测（2026-09-08，基准日前收=2026-09-07）：

| 判定基准 | 涨停家数 | 与权威口径分歧 |
|---|---|---|
| `stk_limit.up_limit`（权威） | **75** | — |
| 名称 ST + 代码前缀启发式 | 83 | 10 只（9 只 ST 名称股真实限幅为 10%、1 只北交所取整差 1 分） |

分歧样例：`ST晨鸣` 当日 `up_limit=2.13`（前收 1.94 → 真实限幅 10%），启发式按 5% 给出 2.04 → 制造幽灵涨停。
`stocks.name` 是**当日快照**，不是历史名称，所以"名称含 ST ⇒ 5%"在历史回放时必然错。

**决策 2：`prev_close` 必须用 `stk_limit.pre_close`，不能用库内 `LAG(close)`。**

实测：把窗口前一日误写成 09-04（真实上一交易日 09-07）时涨停数从 75 变 142，**无任何报错**；除权日同样错。
`stk_limit` 提供交易所口径的 `pre_close`（实测 5,637/5,637 非空，但需显式传 `fields`；见下文），同时解决了 `daily_quotes.pre_close` 在生产库尚未迁移（当前 alembic=`b2f3c4d5e6a7`，落后 head）时不可用的问题。

两个实现硬条件（实测 2026-09-14）：①`pre_close` 在 TuShare 文档里是「默认显示 = N」字段，不传 `fields` 只回 `[trade_date, ts_code, up_limit, down_limit]`（5,637 行），落库整列 NULL 且不报错；②它的语义是「本交易日的前收」，算某日涨跌幅必须取**该日行**的 `pre_close`（取前一日行 = 静默多算一天，实测昨日涨停股今日均值 2.8225% → 13.9488%）。

**决策 3：自算路径必须先于 Web 路径落地，且 Web 失败不构成功能降级。**

理由：兜底路径若自身外呼，就不是兜底。本地自算的权威性来自"交易所口径限价 + 库内日线"，可复现、可回放、可离线。

**决策 4：不实现启发式兜底。**

限价缺失时返回 `items: [] + limits_present: false + degraded_reason`，**不**输出已知错误的比例推算值。修复路径是补数任务，不是猜。

## 三、口径定义

### 3.1 涨停/跌停/炸板

```python
is_lu   = close >= up_limit - 0.005          # 收盘封板
touched = high  >= up_limit - 0.005          # 盘中触及过涨停
is_ld   = close <= down_limit + 0.005
炸板     = touched and not is_lu
```

`0.005` 容差是**为了吸收浮点噪声而保留**；`up_limit`/`down_limit`/`pre_close` 一律以 `Numeric(12,4)` 落库，与 `daily_quotes.close` 同型，因此比较是精确的（实测 75/75 干净命中，无边界抖动）。

### 3.2 连板数 `streak`

对候选股窗口内的行做 gaps-and-islands（`is_lu` 相同的最长连续行段），段内序号即该日期的 `streak_upto`。**窗口查询必须回整段交易日**（不是只回 `as_of`/`as_of_prev`），否则 `N天M板`/`missing_days` 无数据可算。实现上 `grp = rn_all - rn_by_islu` 只保证**组内常量**、不保证**组间唯一**（不同 `is_lu` 的岛会撞号），所以 `streak_upto` 的 `PARTITION BY` 必须带 `is_lu`（`stock_id, is_lu, grp`）；实测 2026-08-18~09-08 窗口内有 4 行 `is_lu` 因此被虚高（600127 报 3 实为 1）。
`streak` = 该股在 `as_of` 的 `streak_upto`。

**停牌 policy（必须显式、必须有测试）**：policy A —— 停牌日**既不计入也不打断**连板（与东财 `lbc` 一致，也是用户拿来对照的口径）。
实测依据：`002274 华昌化工` 在 08-26~09-01 停牌，窗口内 12 个交易日只有 7 天有行情；按 policy A 其复牌后的连续涨停仍算同一梯队。
`missing_days = 市场交易日数 - 该股窗口内行数` 必须随标的下发，让 UI 能披露停牌股。

### 3.3 `N天M板`

- `boards_in_window` M = 最近 `lookback`（默认 10）个**市场交易日**内 `is_lu` 的行数
- `days_span` N = 最早那次 `is_lu` 所在日 → `as_of`（含）之间的**市场交易日**数

"3天3板"= 连续三日板；"5天3板"= 五日窗口内三板（断板后回封）。`streak` 与 `N天M板` 是两个字段，不互相派生。

### 3.4 晋级率（交集式，分母显性）

```
1进2 = |{昨日 streak_upto==1 且 is_lu} ∩ {今日 is_lu 且 streak_upto==2}| / |{昨日 streak_upto==1 且 is_lu}|
2进3 = 同构（level=2）
```

- 分子用**交集**而非"今日二板家数"，避免停牌/异常序列污染。
- 每条晋级率必须回传分母 `n`；`n < 5` 时标 `noisy: true`（1/1 = 100% 不是信号）。

### 3.5 板块最高板（申万 L3）

按 `sw_l3_code` 分组，取 `max(streak)`；龙头 = `streak DESC, amount DESC, symbol ASC`（**确定性 tiebreak**，否则"龙头"在两次相同请求间跳变）。
L3→L2→L1 走 `sw_industry_classes.parent_code` 两跳链（同 `market_service._SW_PERF_SQL` 已验证的链：L1=31 / L2=134 / L3=346）。
映射不到的标的进 `unclassified_count` 兜底桶，并回传 `sw_coverage`（实测 `sw_industry_members` 覆盖 4,262/5,513 只 = 77%）。

### 3.6 情绪温度计

| 字段 | 定义 |
|---|---|
| `zt_count` / `dt_count` / `zb_count` | 当日涨停 / 跌停 / 炸板家数（**全市场口径**，不是候选集合口径） |
| `broken_rate` | `zb_count / (zt_count + zb_count)` |
| `yzt_avg_pct` | 昨日涨停股今日 `(close - pre_close)/pre_close*100` 的均值（`pre_close` 取**今日行**） |
| `yzt_avg_open_premium` | 同上但用 `open`（集合竞价溢价） |
| `promo_1to2` / `promo_2to3` | §3.4，各带 `n` / `noisy` |
| `max_streak` | 当日最高板高度（空间板） |

**全市场口径是硬要求**：候选集合口径会把 09-08 的炸板数从 39 算成 12（~3 倍偏差），因为炸板的票不在"今日或昨日涨停"候选集里。

**这 9 个数必须与日表列 1:1（2026-10-18 补齐）**：`market_sentiment_daily` 原有 8 个聚合，
`yzt_avg_open_premium` 与 `yzt_n` 每天算出却从未落库 ⇒「今开溢价」卡没有历史、均值也无法与样本量
一起读。现已补列并由 `persist_snapshot` 一并写入；历史行由
`backend/scripts/backfill_sentiment_metrics.py` 只补 NULL。

### 3.7 周期阶段（启发式，2026-10-19）

把"今天什么水平"升级为"处在周期哪一段"。只用三个已冻结的维度：涨停家数、炸板率、最高板；
每天先算 **PIT 250 日分位**（只用当天及之前），再按规则判阶段（完整规则与理由见
[ADR 0022](../decisions/0022-sentiment-regime-and-sample-gate.md)）：

| 条件 | 阶段 |
|---|---|
| 涨停 ≤ 40 家 且 涨停分位 ≤ 25 且 炸板分位 ≤ 60 | 冰点 |
| 涨停分位 < 50 且 炸板分位 ≥ 60 | 退潮 |
| 涨停分位 < 50 | 修复 |
| 涨停 ≥ 80 家 且 涨停分位 ≥ 85 且 最高板 ≥ 5 且 最高板分位 ≥ 80 | 高潮 |
| 炸板分位 < 60 | 发酵 |
| 其余 | 分歧 |

三条硬约束：**绝对水位守卫**（分位在横盘窗口会饱和到 100，不能只看分位）；**持续性 2 天**
（但最后一天以原始判定为准）；**版本化**（`REGIME_VERSION`，改阈值必须同步本文与 ADR）。
阶段是描述性标签，不是交易信号，UI 固定文案"启发式规则，不是交易信号"。

### 3.8 小样本与区间（2026-10-19）

样本型指标：晋级率（`promo_*_n`）、昨日涨停均值 / 今开溢价（`yzt_n`）、炸板率
（分母 `zt_count + zb_count`）。

- **`n < 5` 的日子**：值仍进 `series`（`low_sample=true`，图上是空心点），但**不进**
  统计量、分位、分布、连续天数；hero 显示"样本不足"，不给分位。
- 比值类 `n >= 5` 时给 **Wilson 95% 区间**（`latest_interval`）。
- 趋势线只连**有效点**（`connectNulls` 跨过低样本日），低样本原始值用空心点展示：线表达趋势，点表达事实。

**口径边界（[ADR 0021](../decisions/0021-sentiment-metric-tracking.md)）**：日表只由**收盘口径**
（`daily_quotes` + `stock_price_limits`）写入；盘中口径（东财涨停池）只服务实时读面与
`market_sentiment_intraday` 分钟级缓存，**不写日表**（盘中 `dt_count`/晋级率无独立信号源，混入会
让"每天一个数"的历史变成两种口径）。卡片详情页在**收盘口径**下才可点，正是因为盘中不可回放。

## 四、数据落地（2 张表）

### `stock_price_limits`（权威限价，交易所口径）

`id / trade_date / stock_id / ts_code / pre_close / up_limit / down_limit / created_at`，唯一键 `(trade_date, stock_id)`，价格列 `Numeric(12,4)`（`pre_close` 需显式传 `fields` 才返回，否则整列 NULL）。

- **用 `stock_id` 而非 `ts_code` 做键**：`stocks` 表没有 `ts_code` 列（只在 `detail` JSONB 里），用 JSONB 做 join 需函数索引且每次读都要过 `stocks`；落库时用既有 `_stock_to_ts_code(exchange, symbol)` 解析成 `stock_id`。
- 只落能映射到 A 股 `stocks` 的行（实测单日 5,637 行中 5,499 行可映射，其余为基金/B 股）。
- **不额外建索引**：唯一键 `(trade_date, stock_id)` 已服务日筛，窗口侧走 hash join（实测单日 hash 2.6ms / 317kB）。82k 行（20 交易日）规模下加第二个索引是纯写放大。

### `market_sentiment_daily`（情绪周期聚合，约 12 个数字/日）

`trade_date`（唯一）/ `zt_count` / `dt_count` / `zb_count` / `broken_rate` / `yzt_avg_pct` / `yzt_avg_open_premium` / `yzt_n` / `promo_1to2` / `promo_1to2_n` / `promo_2to3` / `promo_2to3_n` / `max_streak` / `max_streak_symbol` / `source`。

**纯派生缓存**：可随时从 `daily_quotes + stock_price_limits` 重建，绝不是真相来源。存在的唯一理由是跨月的情绪周期时序图重算昂贵。

**不建逐日明细表**：`daily_quotes + stock_price_limits` 本身就是历史；实测当日约 75 只候选的一次完整梯队计算只需一条 SQL（16 交易日整窗 2,411 行 / ~48ms，见 §六）。建明细表 = 复制真相 + 多一条会过期的写入链路。

## 五、API 契约

前缀 `/api/v1/market`。

```
GET /limit-up-ladder?date=YYYY-MM-DD&lookback=10
GET /sector-limit-up?date=&sw_l1=
GET /yesterday-limit-up?date=
GET /sentiment/calendar?days=30
GET /sentiment/trends?days=250
GET /sentiment/metrics/{metric_key}?days=250
GET /sentiment/pulse?days=60&benchmark=399006.SZ
GET /limit-up/stock-history?days=20&min_streak=2&limit=300
```

公共头（**契约字段，不是 UI 装饰**）：

```json
{
  "as_of": "2026-09-08",
  "as_of_prev": "2026-09-07",
  "source": "local_calc",
  "limits_present": true,
  "is_partial": false,
  "sw_coverage": 0.9333,
  "lookback": 10,
  "degraded_reason": null
}
```

### `source` 由数据可用性决定，不由偏好决定

1. `stock_price_limits` 有该日 **且** `daily_quotes` 当日行数 ≥ `PARTIAL_QUOTE_FLOOR`(4000，正常 5,490) → `local_calc`，`is_partial=false`。
2. 否则 → `items: []` + `limits_present=false` + `degraded_reason`（**不猜**）。

Web 附加增强（可失败、不影响主路径）：`source` 当前只有 `local_calc`，Web 只供增强字段（封板/封单/炸板次数），不产出梯队/板块/KPI（东财 `hybk` ≠ 申万 L3）。取数按 **`as_of`**（**必须传 `date`**，不传返回 `rc=102/data=null`）；失败只 log，`seal_*` 保持 `null`。不做交易时段判断：`daily_quotes` 只回补到上一个工作日，`latest_quote_date` 永远不是今天。

> **可用窗口有限（2026-09-14 实测）**：该端点只服务最近约 20 个交易日，更早的日期返回 `rc=0 / pool=[]`（实测 20260825 有行，20260820、20260814、20260807、20260707 均 0 行）。因此对更早的 `as_of`，增强会静默返回空、`seal_*` 保持 `null`——这是**预期行为**（该端点不是历史源），不是故障；不要为此加重试或把空池当错误。响应里的 `qdate` 恒为当天，**不能**用来校验请求日期（实测 `date=20260908` 时 `qdate=20260914`，但 `pool` 内容与 20260908 完全一致）。

### 单指标详情 `GET /sentiment/metrics/{metric_key}`（2026-10-18）

- `metric_key` ∈ `SENTIMENT_METRIC_KEYS`（9 个，与温度计卡片 1:1）；未知 key → **404**（不是空图）。
- 读 `market_sentiment_daily` 最近 `days`（默认 250、上限 500）行，**读时计算、不物化**：
  `stats`（min/p10/p25/median/p75/p90/max/mean/std）、`distribution`（等宽 10 箱）、
  `streak`（以窗口中位数为界的连续同向天数）、`percentile_rank`（`100 × count(v ≤ latest) / n`）、
  `peers`（9 个指标各自的最新有效值）。
- 有效样本 = 值非 NULL **且**（样本型指标）分母 > 0；阈值：统计 ≥5 个、分布 ≥10 个、分位 ≥60 个
  （`MIN_PERCENTILE_SAMPLES`）。不足时对应字段为 `null`/`[]`，**不给假数字**。
- 响应里 `metric.caliber` 是本章 §3.6 口径原文的删减；改口径须两处一起改。
- 前端详情页 `/market/sentiment/:metric` 只做量纲渲染（`ratio ×100`），不在浏览器里重算统计。

### 情绪脉搏 `GET /sentiment/pulse`（2026-10-19）

- `days` ∈ 5–250（默认 60）：只影响展示与指数对比窗口；**阶段分位恒用 250 日 PIT 窗口**
  （后端多取 250 行上下文），避免"窗口越长阶段越不同"。
- 返回：`series`（9 个指标的逐日序列）、`regime`（`current` + `segments`）、
  `benchmark`（`399006.SZ` 创业板指 / `000001.SH` 上证指数，5 日收益）、
  `comparison`（情绪与指数都转 **PIT 250 日分位**再同轴）、`divergence`（连续 ≥3 日差 ≥30pp）。
- 本地 `index_dailies` 未落中证1000，故不提供 `000852.SH`；未知 benchmark → 404。
- 前端「情绪脉搏」：左侧阶段栏 + 4 张 small multiples（共享时间轴、hover 联动）+
  指数对比图；详情页的背景带与 pulse 用同一套 `regime`。

### 个股涨停事实多日读面 `GET /limit-up/stock-history`（2026-11-11）

单表读面：`market_limit_up_stock_daily`（**唯一事实源**，回补后 261 个交易日 / 4.4 万行）。
行 = 股票、列 = 交易日；后端**只聚合**，不重算连板、不插值、不写库、不缓存。

- 参数：`days` 5–60（默认 20）、`min_streak` 0–10（默认 2；`0` = 全部含仅炸板票）、
  `limit` 1–1000（默认 300，超出部分由 `truncated` + `total` 披露）。
- `as_of` = 事实表自身的 `max(trade_date)`（不是"今天"），空表时回落 `latest_quote_date`。
- `dates` **只含有事实行的交易日**：某天整表缺行时进 `missing_dates`，
  `degraded_reason="facts_gap"`。**不插全 `none` 的空列** —— 空列等于断言"那天没人涨停"。
- 单元格状态（固定顺序 `is_lu > is_zb > prev_is_lu`）：`limit_up` 收盘涨停 /
  `broken` 炸板 / `dropped` 昨日涨停今日断板 / `none` **未上榜**。`none` ≠ 停牌 ≠ 未涨停
  （事实表行集是候选窗口，不是全市场）。`streak` 只在 `limit_up` 格有值。
- 行聚合：`max_streak` / `boards`（涨停次数）/ `broken_days` / `last_limit_up` /
  `current_status` / `current_streak`；排序 `current_streak DESC, max_streak DESC,
  boards DESC, last_limit_up DESC, symbol ASC`。
- 无数据回 **200 + `degraded_reason`**（`no_fact_rows` / `facts_gap`），不 404/500；
  参数越界 422。
- 前端消费点：**`/market?tab=lifecycle` 分区的第一张卡「热度股追踪」**（`HeatStockMatrix`，
  `features/market/lifecycle/`）。2026-11-12 曾把它降级成轮次抽屉里的一条 45 格窄条，同日晚改为
  恢复成整表并回到分区首位——窄条既看不清"这只票最近怎么走"，又让同一份事实有两处不同尺度的读法；
  轮次抽屉（`EpisodeDrawer`）现在只留本轮关键字段，**不再**画矩阵。
  整表形态：行=股票（整行可点 → `/company/:symbol`，名称为真实链接），列=交易日，`10D/20D/30D/60D` ×
  `≥2板/≥1板/全部` 读法控件在卡内；单元格语义不变（数字=连板高度 / 炸 / 断 / ·），图例固定写明
  "空白不等于停牌"。跌停方向不渲染本卡（该端点只有涨停侧事实）。
  `window.days ≠ window.samples` 时如实说明"历史不足，不插值"；**不**随
  `mode=close|intraday` 切换（事实表只冻结收盘判定）。

### 生命周期读面（2026-11-12，`/market?tab=lifecycle`）

三个新端点（公开读，全部读时计算/读穿缓存，不物化新表）：

```
GET /limit-up/lifecycle?days=15|30|45|60|90&sort=hot|space|fade|new&stage=all|first|board|broken|dropped&min_boards=1..10&limit=1..500&direction=up|down
GET /limit-up/movers?date=&limit=1..100&mode=close|intraday&direction=up|down
GET /limit-up/premium-stats?days=30..250
```

- **episode（轮次）**：该股在窗口内 hot day（有事实行的交易日）的极大连续段；断 1 个交易日
  即新轮次。字段：`start_date/end_date/days/boards/broken_days/dropped_days/max_streak/
  stage/still_hot/age/seal_time_first/seal_fund_latest/seal_ratio_latest/break_count_total`。
  `age` 按**交易日**计（自然日会把长假读成退潮）。
- **`hot` 排序**先看今日阶段（board 0 / first 1 / broken 2 / dropped 3 / silent 4），再看
  `still_hot`、封板时间升序、封单比降序、最高板、代码 —— 已断板的票不得排在今日 3 连板之前。
- **今日异动 6 组**：`space`(≥4连板) / `promoted`(2-3) / `first`(窗口内首次上板) /
  `revived`(曾上板后再首板) / `broken`(炸板) / `dropped`(断板)。每组后端排好序并各自截断。
- **次日溢价统计**：样本 = 涨停事实行 + 次一交易日（交易日配对由 SQL 用日期数组给出，不猜日历），
  跳过次日停牌/缺行（缺失 ≠ 0%）。桶：封板时间 5 档 × 板高 4 档；`n<20 → low_sample`。
  `window.samples` 报**被采样**的天数（服务多取 1 天只为提供"次日"）。
- **跌停方向**：`direction=down` 读 `market_limit_down_stock_daily`，字段映射
  `is_dt→is_lu / is_open(跌停打开)→is_zb / prev_is_dt→prev_is_lu`，封板三列恒 NULL。
  对账口径：`count(is_dt) per day == market_sentiment_daily.dt_count`（262 天 0 偏差）。
- **盘中**：`mode=intraday` 只支持涨停方向，用东财涨停池构造时点快照（不落库），
  `source="eastmoney_intraday"` + `degraded_reason="intraday_partial"`（无历史 →
  `revived`/`dropped` 恒空）；池不可用 → `intraday_fallback=true` 回落收盘。

### 降级矩阵

| 字段 | `local_calc` | Web 增强（可失败） |
|---|---|---|
| `streak` / `N天M板` / 梯队 / 板块最高板 / 晋级率 / 情绪 KPI | ✅ | —（东财 `hybk` ≠ 申万 L3，不提供） |
| `seal_time` 首次封板时间 | `null` → UI `--` | ✅ |
| `seal_fund` 封单资金 | `null` → UI `--` | ✅ |
| `break_count` 炸板次数 | `null` → UI `--` | ✅ |

### UI 呈现契约（2026-09-15 重设计，与前端组件对齐）

**比值字段的百分比换算是 UI 职责**：`broken_rate` / `promo_1to2` / `promo_2to3` 后端是 0-1 比值，UI 必须 ×100 渲染（`0.4062 → 40.62%`）；直接 `toFixed(2)%` 会显示成 `0.41%`（2026-09-15 前的实际线上 bug）。`yzt_avg_pct` / `yzt_avg_open_premium` 本身已是百分数口径，原值直显。

**情绪温度计**（`SentimentThermometer`，替代旧 `SentimentHeader` datarow 版式）：

- 三大计数（涨停/炸板/跌停）大数字瓦片 + 多空力量条（家数占比，零值段隐藏）；
- 二级瓦片：炸板率 / 昨日涨停均值（注 `n=yzt_n`）/ 今开溢价均值 / 1进2 / 2进3（`noisy` 时数值弱化并注 `n=N，样本小`）/ 最高板；
- **卡片可点（2026-10-18）**：收盘口径下每个瓦片是 `<Link>` 到 `/market/sentiment/{metric}`（键盘可达、
  可中键新开）；盘中口径**不可点**——盘中不落库，点进去只会看到另一种口径的旧序列。
- **情绪脉搏（2026-10-19）**：温度计之前的一条"仪表带"（非卡片）：左侧当前阶段 + 三个输入分位，
  右侧 4 张 small multiples（涨停家数/炸板率/最高板/1进2），底部情绪 vs 创业板指同分位轴对比；
  `20D/60D/120D/250D` 与基准切换写进 URL（`?pulse=60&bench=399006.SZ`），不触发整页重挂。
- **详情页窗口（2026-10-19）**：`?days=20|60|120|250`（默认 250）；统计/分位/分布随窗口重算，
  阶段背景带恒用 250 日 PIT；低样本日空心点、不进统计。
- 环比 chip 与涨停/跌停趋势线来自 `GET /sentiment/calendar`：取 `trade_date < as_of` 的最近一点做环比，无前值只藏 chip 不造假；趋势序列在日历滞后于 `as_of` 时以实时 KPI 补末点，保证线尾与主卡一致；`<2` 点显示"累积中"占位。日历查询失败不阻断主数据。

**连板梯队**（`LimitUpLadder` 分档列版式）：

- 每档一卡：板高热度色阶（涨色 alpha 随板高加深，streak≥4 归最高档）+ 家数占比条 + 家数 chip；卡顶汇总 pill（空间板/连板/首板家数）是对已下发 echelons 的呈现级聚合，不新造口径；
- 档内按 `seal_time` 升序（越早封越强，null 排最后）；个股行可点跳 `/stock/:symbol`；
- 徽标披露：`N天M板` 仅在 `boards_in_window ≠ streak` 时显示；`缺少 N 个交易日`（停牌）恒显；`炸板 N 次` 仅 `>0` 时显示（0/null 不占位，封板质量由封单额表达）；封单额仅 Web 增强命中时显示；
- 首板档默认展示 12 家，超出折叠并提供"展开全部"（`sentiment-ladder` 根类名与上述文案是 e2e 契约，`e2e/limitUpSentiment.spec.ts`）。

**申万三级最高板**（`SwL3LimitUpBoard` 热度榜版式，2026-09-15 重设计替代 Segmented+Table）：

- 一级行业过滤用 CheckableTag（可换行 + 家数徽标）——block Segmented 塞 21 个 L1 会把标签截成单字（不可用）；「仅看 ≥2 板」开关缓解 38 行全量扫读；
- 行内板高渲染为 4 格热度色阶（与梯队同语义，streak≥4 封顶）+ 家数占比条；排序 板高 desc → 家数 desc → l3Code（确定性）；
- `.sector-limit-up` 根类与行点击跳龙头个股为 e2e 契约。

**「昨日涨停今日表现」的 as_of 口径（防误读，2026-09-15）**：卡头「数据截至」必须用**表现日** `as_of`（如 9/14）；涨停日样本 `as_of_prev`（如 9/11）在卡内首行显式标注（"统计 9月11日 涨停股在 9月14日 的表现 · 行情 T+1 回补"）。只标 `as_of_prev` 会被用户误读为"数据落后一个交易日"——该卡最新表现日比梯队卡看起来"旧"是双日口径使然，不是数据陈旧；当日表现等 T+1 行情回补后由下一次计算自然生成。

## 六、性能与 SQL 约定（实测）

**查询形状决定性能，不是索引**：

| 形状 | 计划 | 耗时 |
|---|---|---|
| 限价表驱动、逐股索引探测 | Nested Loop，5,499 次 probe | 620 ms |
| **候选 CTE 先收敛（75 只）再回查窗口** | `Bitmap Heap Scan daily_quotes` + `Index Scan idx_daily_quotes_stock_date` | **~48 ms**（16 交易日整窗 2,411 行） |

**候选集必须 `DISTINCT`**：`cand` 是"今日 ∪ 昨日"涨停并集，两日都涨停的股票会在 `cand` 里出现两次 → `JOIN cand` 扇出 → 实测涨停数 94（真值 75）、并凭空造出 8 连板。同一查询加 `DISTINCT` 后完全一致。
（与仓库既有"扇出校验"教训同源：聚合前先证 `count(*) == count(DISTINCT 键)`。）

**两条查询，不能合并**：候选窗口查询（梯队/晋级）与当日全市场广度查询（涨停/跌停/炸板家数）口径不同，合并即错。

**窗口不能截成两天**：候选窗口查询要回整段交易日。只回 `as_of`/`as_of_prev` 会让 4 连板显示 `days_span=1`、`boards_in_window≤2`，
并把每只票的 `missing_days` 算成「窗口天数 - 2」（16 窗口 → 14）。实测同一窗口：整窗 2,411 行 vs 只回两天 302 行。

（2026-09-14 复测：`uq_daily_quotes_stock_date` 与 `idx_daily_quotes_stock_date` 同列，规划器按 OID 任选其一，
断言具体索引名会误红；旧稿的「34 ms / 895 行」与自己的 SQL 对不上（该 SQL 只回两天），已作废。）

## 七、非目标

不做分笔/封单采集、不做逐日明细表、不做启发式比例推算、不做 Web-first。
