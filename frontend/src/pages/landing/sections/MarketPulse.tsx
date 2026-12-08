import { Link } from "react-router-dom";
import { Tooltip } from "antd";
import { InfoCircleOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { fetchDistribution } from "@/shared/api/market";
import { fetchGlobalIndices } from "@/shared/api/marketData";
import type { GlobalIndexCard } from "@/shared/api/marketData";
import { DistributionBars } from "@/features/market/components/DistributionBars";
import { FreshnessNote } from "@/shared/ui";
import type { DistributionBucket } from "@/features/market/components/DistributionBars";
import { pickCoreIndices } from "@/features/market/components/coreIndices";
import { useTheme } from "@/app/theme-context";
import { useMarketPolling } from "@/features/market/hooks/useMarketPolling";

/** 恒定 8 格：优先核心 6 码，缺谁用任意市场的其余指数顺位补齐（共享选择器） */
const TICKER_COUNT = 8;

/**
 * 与市场页 DistributionChart 同一套分桶口径，保证宣传页与工作台数字一致。
 * 两侧必须对称且穷尽 11 桶：`0~1%` 归上涨、`0~-1%` 归下跌——旧实现漏掉 `0~1%`，
 * 会把该桶 900+ 只个股从「上涨」家数里静默丢掉。
 */
const UP_RANGES = ["0~1%", "1~3%", "3~5%", ">5%", "涨停"];
const DOWN_RANGES = ["跌停", ">-7%", "-5~-7%", "-3~-5%", "-1~-3%", "0~-1%"];

function directionOf(range: string): DistributionBucket["direction"] {
  if (UP_RANGES.includes(range)) return "up";
  if (DOWN_RANGES.includes(range)) return "down";
  return "flat";
}

function formatPrice(value: number): string {
  return value.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function MiniSparkline({
  points,
  tone,
}: {
  points: number[];
  tone: "up" | "down" | "flat";
}) {
  if (points.length < 2) return null;
  const w = 68;
  const h = 26;
  const pad = 2;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = max - min;
  const step = (w - pad * 2) / (points.length - 1);

  const coords = points.map((v, i) => {
    const x = pad + i * step;
    const y = span === 0 ? h / 2 : pad + (1 - (v - min) / span) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const linePath = coords.join(" ");
  const areaPath = `${pad},${h - pad} ${linePath} ${(w - pad).toFixed(1)},${h - pad}`;

  return (
    <svg
      className={`landing-ticker-spark landing-ticker-spark--${tone}`}
      viewBox={`0 0 ${w} ${h}`}
      width={w}
      height={h}
      aria-hidden="true"
    >
      <polygon className="landing-ticker-spark-area" points={areaPath} />
      <polyline className="landing-ticker-spark-line" fill="none" points={linePath} />
    </svg>
  );
}

function Ticker({ index }: { index: GlobalIndexCard }) {
  const pct = index.pctChange;
  // 涨跌幅缺失（EOD 兜底且 spark 不足）时与价格同口径显示 "--"，不得回退成 0.00%
  const tone: "up" | "down" | "flat" =
    pct == null || pct === 0 ? "flat" : pct > 0 ? "up" : "down";
  const sparkTone: "up" | "down" | "flat" =
    index.spark.length > 1
      ? index.spark[index.spark.length - 1] - index.spark[0] > 0
        ? "up"
        : index.spark[index.spark.length - 1] - index.spark[0] < 0
          ? "down"
          : "flat"
      : tone;

  return (
    <Link to={`/index/${index.tsCode}`} className="landing-ticker index-ticker">
      <div className="landing-ticker-head">
        <span className="landing-ticker-name" title={index.name}>
          {index.name}
        </span>
        <span className="landing-ticker-market">{index.market}</span>
      </div>

      <div className="landing-ticker-main">
        <span className="landing-ticker-price num">
          {index.price != null ? formatPrice(index.price) : "--"}
        </span>
        <MiniSparkline points={index.spark} tone={sparkTone} />
      </div>

      <div className="landing-ticker-foot">
        <span className={`landing-ticker-chip landing-ticker-chip--${tone} num`}>
          {pct != null ? `${pct > 0 ? "+" : ""}${pct.toFixed(2)}%` : "--"}
        </span>
        {index.change != null && (
          <span className={`landing-ticker-abs landing-ticker-abs--${tone} num`}>
            {index.change > 0 ? "+" : ""}
            {index.change.toFixed(2)}
          </span>
        )}
      </div>
    </Link>
  );
}

function TickerSkeletons() {
  return (
    <div className="landing-ticker-row">
      {Array.from({ length: TICKER_COUNT }, (_, i) => (
        <div key={i} className="landing-skeleton" style={{ height: 96 }} />
      ))}
    </div>
  );
}

/**
 * 实时脉搏卡内容：公开指数 8 格（含迷你走势线 + 柔和语义涨跌徽章）+ 涨跌宽度概览与 11 桶分布。
 * 指数条常驻 300s 轮询（含美股/欧股），涨跌分布随 A 股时段（开市 30s / 休市停）。
 * 免登录可读；两条查询各自独立降级，任一失败不影响另一块。
 */
export function MarketPulse() {
  const { colors } = useTheme();
  const { refetchInterval: indexRefetchInterval } = useMarketPolling("global-index");
  const { refetchInterval } = useMarketPolling();

  const indicesQuery = useQuery({
    queryKey: ["market", "global-indices"],
    queryFn: fetchGlobalIndices,
    refetchInterval: indexRefetchInterval,
  });

  const distQuery = useQuery({
    queryKey: ["market", "distribution"],
    queryFn: fetchDistribution,
    refetchInterval,
  });

  const indices = indicesQuery.data ? pickCoreIndices(indicesQuery.data, TICKER_COUNT) : [];

  const dist = distQuery.data?.items ?? [];
  // 空数组不是「全平盘」而是「分布不可用」——缺失与零值语义不同，不能渲染成 上涨 0 · 下跌 0
  const hasDistribution = dist.length > 0;

  const buckets: DistributionBucket[] = hasDistribution
    ? dist.map((d) => ({
        label: d.range,
        count: d.count,
        direction: directionOf(d.range),
      }))
    : [];

  const sumOf = (ranges: string[]) =>
    dist.filter((d) => ranges.includes(d.range)).reduce((s, d) => s + d.count, 0);

  const up = hasDistribution ? sumOf(UP_RANGES) : null;
  const down = hasDistribution ? sumOf(DOWN_RANGES) : null;
  const total = up != null && down != null ? up + down : 0;
  const upPct = total > 0 && up != null ? Math.round((up / total) * 100) : 0;
  const downPct = total > 0 ? 100 - upPct : 0;

  return (
    <div className="landing-pulse-body">
      {indicesQuery.isLoading ? (
        <TickerSkeletons />
      ) : indices.length > 0 ? (
        <div className="landing-ticker-row">
          {indices.map((idx) => (
            <Ticker key={idx.tsCode} index={idx} />
          ))}
        </div>
      ) : (
        <div className="landing-placeholder">行情数据暂不可用，请稍后重试</div>
      )}

      <div className="landing-pulse-breadth">
        <div className="landing-pulse-overview">
          <div className="landing-pulse-dist-head">
            <span className="landing-pulse-dist-title">A 股涨跌宽度</span>
            <Tooltip title="指数快照自动刷新；涨跌分布与家数汇总按当日收盘口径（T+1）统计，与行情页同源。">
              <InfoCircleOutlined className="landing-pulse-info-icon" aria-label="口径说明" />
            </Tooltip>
          </div>

          <FreshnessNote asOf={distQuery.data?.asOf} quality={distQuery.data?.asOfQuality} />

          <div className="landing-pulse-summary">
            {up != null && down != null ? (
              <>
                <div className="landing-breadth-stats">
                  <div className="landing-breadth-stat">
                    <span className="landing-breadth-label">上涨 </span>
                    <b className="landing-breadth-num num" style={{ color: colors.up }}>
                      {up.toLocaleString()}
                    </b>
                  </div>
                  <div className="landing-breadth-stat landing-breadth-stat--right">
                    <span className="landing-breadth-label">下跌 </span>
                    <b className="landing-breadth-num num" style={{ color: colors.down }}>
                      {down.toLocaleString()}
                    </b>
                  </div>
                </div>
                <div className="landing-breadth-meter" aria-hidden="true">
                  <span className="landing-breadth-meter-up" style={{ width: `${upPct}%` }} />
                  <span className="landing-breadth-meter-down" style={{ width: `${downPct}%` }} />
                </div>
                <div className="landing-breadth-pcts num">
                  <span>{upPct}%</span>
                  <span>共 {total.toLocaleString()} 只</span>
                  <span>{downPct}%</span>
                </div>
              </>
            ) : distQuery.isLoading ? (
              <span className="landing-pulse-empty">正在汇总当日涨跌分布…</span>
            ) : (
              <span className="landing-pulse-empty">当日涨跌分布暂不可用</span>
            )}
          </div>
        </div>

        {buckets.length > 0 ? (
          <div className="landing-pulse-dist">
            <DistributionBars buckets={buckets} />
          </div>
        ) : null}
      </div>
    </div>
  );
}
