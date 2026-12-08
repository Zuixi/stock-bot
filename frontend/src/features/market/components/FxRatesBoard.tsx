import { Card, Skeleton, Tag } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchFxRates, type FxRateItem } from "@/shared/api/marketData";
import { DeltaAbsText, DeltaText, FreshnessNote } from "@/shared/ui";
import { Sparkline } from "@/shared/ui/Sparkline";
import { useMarketPolling } from "../hooks/useMarketPolling";
import "./FxRatesBoard.css";

const STALE_TIME = 120 * 1000;

const FX_FMT_4 = new Intl.NumberFormat("zh-CN", {
  minimumFractionDigits: 4,
  maximumFractionDigits: 4,
});
const FX_FMT_2 = new Intl.NumberFormat("zh-CN", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatFxValue(item: FxRateItem): string {
  if (item.price == null || !Number.isFinite(item.price)) return "—";
  if (item.kind === "fx") return FX_FMT_4.format(item.price);
  if (item.kind === "yield") return `${FX_FMT_2.format(item.price)}%`;
  return FX_FMT_2.format(item.price);
}

/**
 * 外汇市场与美 10 年期国债收益率（5 大宏观汇率与利率锚）。
 */
export function FxRatesBoard() {
  const { refetchInterval } = useMarketPolling("global-index");
  const { data, isLoading } = useQuery({
    queryKey: ["market", "fx-rates"],
    queryFn: fetchFxRates,
    staleTime: STALE_TIME,
    refetchInterval,
  });

  const items = data?.items ?? [];

  return (
    <Card title="外汇市场" size="small">
      <FreshnessNote asOf={data?.asOf} />
      {isLoading ? (
        <div className="fx-grid">
          {Array.from({ length: 5 }, (_, i) => (
            <div key={i} className="fx-card">
              <Skeleton active paragraph={{ rows: 2 }} />
            </div>
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="fx-empty">暂无外汇与利率数据</div>
      ) : (
        <div className="fx-grid">
          {items.map((item) => {
            const deltaVal = item.changeUnit === "bp" ? item.change : item.pctChange;
            const sparkColor =
              deltaVal != null && deltaVal > 0
                ? "var(--up)"
                : deltaVal != null && deltaVal < 0
                  ? "var(--down)"
                  : "var(--text-secondary)";
            return (
              <div key={item.code} className="fx-card">
                <div className="fx-card__top">
                  <span className="fx-card__name">{item.name}</span>
                  <Tag style={{ marginInlineEnd: 0, fontSize: 10 }}>{item.code}</Tag>
                </div>
                <div className="fx-card__mid">
                  <span className="fx-card__price num">{formatFxValue(item)}</span>
                  {item.changeUnit === "bp" ? (
                    <DeltaAbsText value={item.change} suffix=" bp" />
                  ) : (
                    <DeltaText value={item.pctChange} />
                  )}
                </div>
                {item.spark.length > 2 ? (
                  <div className="fx-card__spark">
                    <Sparkline
                      values={item.spark}
                      width={120}
                      height={22}
                      color={sparkColor}
                      showEndDot={false}
                    />
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}
    </Card>
  );
}
