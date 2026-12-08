import { useState } from "react";
import { Col, Row, Segmented } from "antd";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ErrorBoundary, SectionCard } from "@/shared/ui";
import type { LifecycleDirection, LifecycleEpisode } from "@/shared/api/lifecycle";
import { fetchLimitUpStockHistory } from "@/shared/api/limitUp";
import {
  EpisodeDrawer,
  HeatStockMatrix,
  LifecycleTable,
  MoversPanel,
  PremiumStatsPanel,
  WatchlistPanel,
} from "@/features/market/lifecycle";
import { MarketSection } from "@/features/market/components";
import { cardFallback } from "./sections";
import { sectionAnchor } from "./sections";

/**
 * `/market?tab=lifecycle`「热度追踪」分区：短线选手的**默认决策面**。
 *
 * 与「短线情绪」Tab 的分工：
 * - 短线情绪 = 当日快照（温度计 / 连板梯队 / 板块 / 昨日涨停）；
 * - 本分区 = **时间维**（一轮怎么开始、怎么退潮）+ 前瞻（次日溢价概率）+ 我的关注。
 *
 * 版式即优先级：热度股矩阵（这只票最近怎么走）→ 异动流（今天要看什么）→
 * 生命周期（这轮走到哪一步）→ 前瞻概率 → 自选。方向开关是分区级的
 * （涨停/跌停共用同一套 episode 引擎）。
 *
 * 跌停方向当前**只有**异动流与生命周期：次日溢价分桶与自选叠加都是涨停侧口径
 * （跌停没有东财盘中池），热度股矩阵也只有涨停事实，所以那几块在 down 下不渲染，
 * 而不是渲染成空壳。
 */
export function LifecycleSection() {
  const [direction, setDirection] = useState<LifecycleDirection>("up");
  const [openEpisode, setOpenEpisode] = useState<LifecycleEpisode | null>(null);
  const isDown = direction === "down";

  // 窗口天数与连板阈值是**读法**（不是口径）：日频事实只有收盘一份，与涨停/跌停方向无关，
  // 故 state 放在分区级、不进抽屉。默认 20D / ≥2板（与迁移前一致）。
  const [heatDays, setHeatDays] = useState(20);
  const [heatMinStreak, setHeatMinStreak] = useState(2);
  const heat = useQuery({
    queryKey: ["market", "limit-up-stock-history", heatDays, heatMinStreak],
    queryFn: () => fetchLimitUpStockHistory(heatDays, heatMinStreak),
    // 跌停方向不渲染热度矩阵：不渲染就不轮询（否则每 60s 白打一次涨停事实查询）。
    enabled: !isDown,
    staleTime: 5 * 60_000,
    refetchInterval: 5 * 60_000,
    refetchOnWindowFocus: true,
    placeholderData: keepPreviousData,
  });

  return (
    <MarketSection
      title="热度追踪（热度股 · 异动流 · 生命周期 · 次日表现 · 我的关注）"
      id={sectionAnchor("lifecycle")}
      testId={sectionAnchor("lifecycle")}
      dimensionStrip={
        <div className="lifecycle-mode-switch" data-testid="lifecycle-direction-switch">
          <Segmented<LifecycleDirection>
            size="small"
            value={direction}
            onChange={setDirection}
            options={[
              { label: "涨停", value: "up" },
              { label: "跌停", value: "down" },
            ]}
          />
          <span className="lifecycle-mode-switch__hint">
            {isDown
              ? "跌停生命周期（收盘口径 · 无盘中池 · 封板明细仅涨停侧可得）"
              : "涨停生命周期 · 收盘口径为权威，盘中为东财时点快照"}
          </span>
        </div>
      }
    >
      <Row gutter={[16, 16]}>
        {isDown ? null : (
          <Col span={24}>
            <SectionCard title="热度股追踪">
              <ErrorBoundary fallback={cardFallback("热度股追踪")}>
                <HeatStockMatrix
                  data={heat.data}
                  loading={heat.isLoading}
                  error={heat.isError}
                  days={heatDays}
                  minStreak={heatMinStreak}
                  onDaysChange={setHeatDays}
                  onMinStreakChange={setHeatMinStreak}
                />
              </ErrorBoundary>
            </SectionCard>
          </Col>
        )}
        <Col span={24}>
          <SectionCard title="今日异动流">
            <ErrorBoundary fallback={cardFallback("异动流")}>
              <MoversPanel direction={direction} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
        <Col span={24}>
          <SectionCard title="生命周期">
            <ErrorBoundary fallback={cardFallback("生命周期")}>
              <LifecycleTable direction={direction} onOpen={setOpenEpisode} />
            </ErrorBoundary>
          </SectionCard>
        </Col>
        {isDown ? null : (
          <>
            <Col xs={24} xl={14}>
              <SectionCard title="次日表现（封板时间 × 板高）">
                <ErrorBoundary fallback={cardFallback("次日表现")}>
                  <PremiumStatsPanel />
                </ErrorBoundary>
              </SectionCard>
            </Col>
            <Col xs={24} xl={10}>
              <SectionCard title="我的关注">
                <ErrorBoundary fallback={cardFallback("我的关注")}>
                  <WatchlistPanel />
                </ErrorBoundary>
              </SectionCard>
            </Col>
          </>
        )}
      </Row>
      <EpisodeDrawer
        episode={openEpisode}
        open={openEpisode !== null}
        onClose={() => setOpenEpisode(null)}
      />
    </MarketSection>
  );
}
