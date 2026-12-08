import type { CSSProperties, ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Alert, Empty, Spin } from "antd";
import { DeltaText } from "@/shared/ui/DeltaText";
import {
  fetchPremiumStats,
  type PremiumAggregate,
  type PremiumCell,
} from "@/shared/api/lifecycle";
import "./PremiumStatsPanel.css";

/**
 * 次日表现（封板时间 × 板高）。
 *
 * 三条纪律（都来自后端契约，不在这里"补算"）：
 * 1. **缺失 ≠ 0%**：`open_win_rate` / `avg_open_premium` / `promotion_rate` 在 `n=0` 时是
 *    `null`，只能渲染 `—`；写 `0.0%` 是在断言"一次没成"，与"没有样本"是两件事。
 * 2. **小样本要弱化并标 n**：`n < 20` 的格子胜率只差一两个样本就会跳 10 个点，
 *    所以既有 `lowSample` 标记（后端闭集）又有 `n` 上屏。
 * 3. **比率口径**：`avg_open_premium` 是**比值**（0.0167 = +1.67%），不是百分数；
 *    格式化时 ×100 并带符号。
 */

/** 统计窗口：120 个交易日（约半年）。窗口再短，分桶后就只剩噪声。 */
const WINDOW_DAYS = 120;

/** 冷启动时先按 20 条算小样本（与后端 `low_sample` 阈值同源，作兜底）。 */
const LOW_SAMPLE_N = 20;

/** 三档热度透明度（无有效胜率时 `--heat` 归 0 = 不给底色）。`--heat` 由格子内联写入。 */
const HEAT_STEPS = [0.06, 0.12, 0.2] as const;

const MISSING = "—";
const MISSING_TITLE = "样本不足";
const LOW_SAMPLE_TITLE = "样本 < 20，仅作参考";

/** 胜率：比值 → 整数百分比；缺失返回 `null`（调用方渲染 `—`，**绝不**回落 0）。 */
function fmtWinRate(ratio: number | null): string | null {
  if (ratio === null) return null;
  return `${Math.round(ratio * 100)}%`;
}

/**
 * 溢价：比值 → 带符号两位小数（`+1.67%` / `−0.40%`）。走 `DeltaText`（符号/配色/两位小数
 * 都由它定，页面不手写 `toFixed`）；缺失返回 `null`，由调用方渲染 `—`。
 */
function Premium({ ratio }: { ratio: number | null }) {
  if (ratio === null) return null;
  return <DeltaText value={ratio * 100} />;
}

/**
 * 底色强度：胜率越高越深，三档。
 * 用 `open_win_rate` 而不是 `n`——同一格子里的 n 只决定"可信度"（虚线边框），
 * 颜色只编码"这件事有多常发生"。
 */
function heatOf(agg: PremiumAggregate | null): number {
  if (!agg || agg.openWinRate === null) return 0;
  if (agg.openWinRate < 0.4) return HEAT_STEPS[0];
  if (agg.openWinRate < 0.6) return HEAT_STEPS[1];
  return HEAT_STEPS[2];
}

/** 小样本判定：以后端 `low_sample` 为准，`n` 作兜底（两个口径漂移时取更保守的一方）。 */
function isLowSample(agg: PremiumAggregate): boolean {
  return agg.lowSample || agg.n < LOW_SAMPLE_N;
}

/** 缺失指标的占位：`—` + 悬停说明，不参与任何颜色编码。 */
function Missing() {
  return (
    <span className="prem__missing" title={MISSING_TITLE}>
      {MISSING}
    </span>
  );
}

function Chip({ label, value }: { label: string; value: ReactNode }) {
  return (
    <span className="prem__chip">
      <span className="prem__chip-label">{label}</span>
      <span className="prem__chip-value num">{value ?? <Missing />}</span>
    </span>
  );
}

function Cell({ cell, seal, board }: { cell: PremiumCell | null; seal: string; board: string }) {
  const win = cell ? fmtWinRate(cell.openWinRate) : null;
  const premiumRatio = cell?.avgOpenPremium ?? null;
  const n = cell?.n ?? 0;
  const low = cell !== null && isLowSample(cell);
  const style = { "--heat": heatOf(cell) } as CSSProperties;

  return (
    <td
      className={`prem__cell${low ? " prem__cell--low" : ""}`}
      data-testid={`premium-cell-${seal}-${board}`}
      style={style}
      title={low ? LOW_SAMPLE_TITLE : undefined}
    >
      <div className="prem__win num">{win ?? <Missing />}</div>
      <div className="prem__sub num">
        {premiumRatio === null ? <Missing /> : <Premium ratio={premiumRatio} />}
        {" · "}
        {`n=${n}`}
      </div>
    </td>
  );
}

export function PremiumStatsPanel() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["market", "limit-up-premium", WINDOW_DAYS],
    queryFn: () => fetchPremiumStats(WINDOW_DAYS),
    staleTime: 600_000,
    refetchInterval: 900_000,
  });

  const days = data?.window.days ?? WINDOW_DAYS;
  const samples = data?.samples ?? 0;

  return (
    <section className="prem" data-testid="premium-stats-panel">
      <header className="prem__head">
        <h3 className="prem__title">次日表现</h3>
        {data ? (
          <span className="prem__range">
            近 <span className="num">{days}</span> 个交易日 · 样本{" "}
            <span className="num">{samples}</span> 条
          </span>
        ) : null}
      </header>

      {isLoading ? (
        <div className="prem__state">
          <Spin />
        </div>
      ) : error ? (
        <Alert
          type="error"
          showIcon
          message="次日表现加载失败"
          description={error instanceof Error ? error.message : undefined}
        />
      ) : !data ? null : (
        <>
          {data.degradedReason === "no_fact_rows" ? (
            <Alert type="warning" showIcon message="今日涨停事实尚未生成" />
          ) : null}
          {data.degradedReason === "facts_gap" ? (
            <Alert
              type="warning"
              showIcon
              message="窗口内缺少涨停事实数据"
              description="晋级率仅按次日事实可观测的样本计算，其余指标仍按可观测价格统计。"
            />
          ) : null}

          <div className="prem__chips">
            <Chip label="次日高开胜率" value={fmtWinRate(data.overall.openWinRate)} />
            <Chip
              label="平均开盘溢价"
              value={
                data.overall.avgOpenPremium === null ? null : (
                  <Premium ratio={data.overall.avgOpenPremium} />
                )
              }
            />
            <Chip label="当日晋级率" value={fmtWinRate(data.overall.promotionRate)} />
            <Chip label="样本" value={String(data.overall.n)} />
          </div>

          {data.samples === 0 || data.degradedReason === "no_samples" ? (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={`近 ${days} 个交易日暂无可统计样本`}
            />
          ) : (
            <div className="prem__scroll">
              <table className="prem__matrix">
                <thead>
                  <tr>
                    <th className="prem__corner" scope="col">
                      封板时间 \ 板高
                    </th>
                    {data.boardBuckets.map((b) => (
                      <th className="prem__colhead" key={b.key} scope="col">
                        {b.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.sealBuckets.map((s) => (
                    <tr key={s.key}>
                      <th className="prem__rowhead" scope="row">
                        {s.label}
                      </th>
                      {data.boardBuckets.map((b) => {
                        const cell =
                          data.cells.find(
                            (c) => c.sealBucket === s.key && c.boardBucket === b.key,
                          ) ?? null;
                        return <Cell key={b.key} cell={cell} seal={s.key} board={b.key} />;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <p className="prem__note">
            口径：收盘涨停当日收盘价 → 次日开盘/收盘；缺口/停牌样本剔除，不填 0。
          </p>
        </>
      )}
    </section>
  );
}
