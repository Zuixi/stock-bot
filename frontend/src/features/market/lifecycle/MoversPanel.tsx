import { useState, type ReactNode } from "react";
import { Alert, Empty, Skeleton } from "antd";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { MOVER_GROUPS, fetchMovers } from "@/shared/api/lifecycle";
import type { LifecycleDirection, MoverGroup, MoverItem } from "@/shared/api/lifecycle";
import { formatAsOfDate } from "@/shared/ui/date";
import { NumberText } from "@/shared/ui/NumberText";
import { WatchButton } from "./WatchButton";
import "./MoversPanel.css";

/**
 * 「今日异动流」面板。
 *
 * 前端只做**展示**，三条纪律：
 * 1. **不排序**（见下方 rows 处的注释）；
 * 2. **缺失就是缺失**：后端给 `null` 一律原文呈现（`—` / `待增强` / `昨日板数缺失`），
 *    绝不回落 0 —— `0板`、`0.0%` 在短线语境里是**反向信号**，比空白更有害；
 * 3. **降级要说清楚**：任何空态都带具体原因（缺多少个交易日 / 该日无行情），
 *    不允许出现一句笼统的"暂无数据"。
 */

/**
 * 封板时间"尚未回填"的文案。
 *
 * 确定性要求：本模块**不读 `Date.now()`**，"待增强"与 `—` 的分支只由
 * (分组, sealTime 是否为 null) 决定，同一份 payload 恒得同一份渲染结果 ——
 * 否则快照测试会随运行时刻漂移，而且"以 asOf 是否等于今天"判分支在跨零点刷新时会突变。
 */
const sealMissingText = "待增强";

/** 组内没有个股时的描述（按组名说清楚，替代通用的"暂无数据"）。 */
const GROUP_EMPTY_FALLBACK = "该分组今日无个股";

function defaultGroup(counts: Record<MoverGroup, number>): MoverGroup {
  // 短线默认看"空间板"（定情绪高度）；空仓期退到"晋级"，再退到列表首项。
  if (counts.space > 0) return "space";
  if (counts.promoted > 0) return "promoted";
  return MOVER_GROUPS[0].key;
}

/**
 * 封板时刻的单元格文案。
 *
 * 后端 `seal_time` 只对"当日在板上"的口径回填（空间板/晋级/炸板/断板）；
 * `first`/`revived` 是"窗口内首次上板"的分组，本身就不带当日封板时刻，
 * 所以这两组缺失写 `—`（本无此值），其余组缺失才写 `待增强`（增强任务未跑到）。
 * 两种缺失语义不同，不能合并成一个文案。
 */
function sealTimeText(group: MoverGroup, sealTime: string | null): string {
  // 行内只给 `HH:MM`（秒对"9:25 还是 9:31 封的"没有信息量，却会撑爆 40px 行）；
  // 完整时刻放 `title`，精确到秒的读者 hover 即得。
  if (sealTime) return sealTime.slice(0, 5);
  if (group === "first" || group === "revived") return "—";
  return sealMissingText;
}

/**
 * 封单占比：`null` 不回落 0；有值统一 `x.x%`。
 *
 * 走 `NumberText`（页面不手写 `toFixed`，`check:data-display` 棘轮）；null 由本组件转成
 * `—` 而不是用 `NumberText` 的 `--`——本表里「上游没给」与「值为 0」必须视觉不同。
 */
function SealRatio({ ratio }: { ratio: number | null }) {
  if (ratio == null) return <>—</>;
  return (
    <>
      <NumberText value={ratio * 100} precision={1} />%
    </>
  );
}

/**
 * 板数单元格。
 *
 * `dropped`（昨日涨停、今日未封）用 `prevStreak` 表达"昨日几板"；
 * `prevStreak == null` 时**不能**写 `0板`（那是"昨天没涨停"的反向断言），
 * 必须明写"昨日板数缺失"。非 dropped 组 `streak` 为 0 时也只是 `—`。
 */
function streakText(group: MoverGroup, item: MoverItem): string {
  if (group === "dropped") {
    return item.prevStreak == null ? "昨日板数缺失" : `昨日 ${item.prevStreak} 板`;
  }
  return item.streak > 0 ? `${item.streak}板` : "—";
}

function MoverRow({
  group,
  item,
  actionLabel,
}: {
  group: MoverGroup;
  item: MoverItem;
  actionLabel: string;
}) {
  return (
    <tr>
      <td className="movers-cell-watch">
        <WatchButton symbol={item.symbol} />
      </td>
      <td>
        <Link className="movers-ident" to={`/company/${item.symbol}`}>
          <span className="movers-name">{item.name}</span>
          <span className="movers-code num">{item.symbol}</span>
        </Link>
      </td>
      <td>
        <span className="movers-badge num">{streakText(group, item)}</span>
      </td>
      <td className="movers-cell-num num" title={item.sealTime ?? undefined}>
        {sealTimeText(group, item.sealTime)}
      </td>
      <td className="movers-cell-num num">
        <SealRatio ratio={item.sealRatio} />
      </td>
      <td className="movers-action">{actionLabel}</td>
    </tr>
  );
}

export function MoversPanel({ direction }: { direction: LifecycleDirection }) {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["market", "limit-up-movers", direction],
    queryFn: () => fetchMovers(direction),
    staleTime: 60_000,
    refetchInterval: 60_000,
  });

  /** `null` = 未手动选过，跟随默认组（数据到了才算得出来，故不写进 state 初值）。 */
  const [picked, setPicked] = useState<MoverGroup | null>(null);

  const counts = data?.counts;
  const active = picked ?? (counts ? defaultGroup(counts) : MOVER_GROUPS[0].key);
  const activeLabel = MOVER_GROUPS.find((g) => g.key === active)?.label ?? GROUP_EMPTY_FALLBACK;
  const rows = data?.groups[active] ?? [];

  const total = data ? MOVER_GROUPS.reduce((sum, g) => sum + data.counts[g.key], 0) : null;

  const degraded = data?.degradedReason ?? null;
  const missingCount = data?.missingDates.length ?? 0;

  let soft: ReactNode = null;
  if (isLoading) {
    soft = <Skeleton active paragraph={{ rows: 4 }} />;
  } else if (isError) {
    soft = (
      <Alert
        type="error"
        showIcon
        message="异动数据加载失败"
        description="每 60 秒会自动重试；期间不展示可能过期的分组。"
      />
    );
  } else if (degraded === "no_fact_rows") {
    soft = (
      <>
        <Alert type="warning" showIcon message="今日涨停事实尚未入库" />
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="今日暂无涨停事实"
        />
      </>
    );
  } else if (degraded === "facts_gap") {
    // 有缺口仍展示已有分组：少几只不等于全错，但必须把"缺了几天"说在前面。
    soft = (
      <Alert
        type="warning"
        showIcon
        message={`缺少 ${missingCount} 个交易日的数据`}
        description="这些交易日的涨停未计入，分组家数可能偏少。"
      />
    );
  } else if (degraded === "date_not_found") {
    soft = <Alert type="info" showIcon message="该交易日没有行情数据" />;
  }

  // no_fact_rows / date_not_found 时没有可展示的个股；facts_gap 仍展示（附告警）。
  const showList =
    !isLoading && !isError && degraded !== "no_fact_rows" && degraded !== "date_not_found";

  return (
    <section className="movers-panel" data-testid="movers-panel" aria-label="今日异动流">
      <header className="movers-head">
        <h3 className="movers-title">今日异动流</h3>
        {data?.asOf ? <span className="movers-date">{formatAsOfDate(data.asOf)}</span> : null}
        {total !== null ? <span className="movers-total num">{total} 只</span> : null}
      </header>

      <div className="movers-chips" role="group" aria-label="异动分组">
        {MOVER_GROUPS.map((g) => {
          const pressed = g.key === active;
          return (
            <button
              key={g.key}
              type="button"
              className={`movers-chip${pressed ? " movers-chip--active" : ""}`}
              aria-pressed={pressed}
              data-testid={`mover-group-${g.key}`}
              title={g.hint}
              onClick={() => setPicked(g.key)}
            >
              <span>{g.label}</span>
              {counts ? <span className="movers-chip__count num">{counts[g.key]}</span> : null}
            </button>
          );
        })}
      </div>

      {soft}

      {showList ? (
        rows.length === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={`${activeLabel}${GROUP_EMPTY_FALLBACK}`}
          />
        ) : (
          <table className="movers-table">
            <thead>
              <tr>
                <th scope="col" className="movers-cell-watch">
                  <span className="movers-sr">自选</span>
                </th>
                <th scope="col">名称</th>
                <th scope="col">板数</th>
                <th scope="col">封板</th>
                <th scope="col">封单</th>
                <th scope="col">动作</th>
              </tr>
            </thead>
            <tbody>
              {/*
                不重排：后端每组已按各自口径排好并**按 limit 截断**。
                前端再排会覆盖口径（空间板按板高、炸板按炸板次数……），
                并且在截断后的子集上排序等于给出"假排名"——那比不排更错。
              */}
              {rows.map((item) => (
                <MoverRow
                  key={`${active}-${item.symbol}`}
                  group={active}
                  item={item}
                  actionLabel={activeLabel}
                />
              ))}
            </tbody>
          </table>
        )
      ) : null}
    </section>
  );
}
