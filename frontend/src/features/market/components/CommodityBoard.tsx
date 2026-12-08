import { useMemo, useState } from "react";
import { Card, Segmented, Skeleton } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchCommodities, type CommodityItem } from "@/shared/api/marketData";
import { DeltaText, FreshnessNote } from "@/shared/ui";
import { Sparkline } from "@/shared/ui/Sparkline";
import { useMarketPolling } from "../hooks/useMarketPolling";
import "./CommodityBoard.css";

const STALE_TIME = 120 * 1000;

const CATEGORY_ORDER = [
  "industrial_metals",
  "precious_metals",
  "energy",
  "ferrous",
  "chemicals_new_energy",
  "agri_shipping",
] as const;

const PRICE_FMT_INT = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });
const PRICE_FMT_DEC = new Intl.NumberFormat("zh-CN", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const PRICE_FMT_3 = new Intl.NumberFormat("zh-CN", {
  minimumFractionDigits: 3,
  maximumFractionDigits: 3,
});

function formatCommodityPrice(v: number | null, code: string): string {
  if (v == null || !Number.isFinite(v)) return "—";
  if (code === "NG") return PRICE_FMT_3.format(v);
  if (Math.abs(v) >= 1000 && Number.isInteger(v)) return PRICE_FMT_INT.format(v);
  return PRICE_FMT_DEC.format(v);
}

/**
 * 大宗商品看板：覆盖工业金属、贵金属、能源、黑色系、化工与新能源材料、农产品与航运。
 * 支持「投资者全览 / 基础核心」切换，缺值渲染 `—`，不造假数。
 */
export function CommodityBoard() {
  const [scope, setScope] = useState<"full" | "core">("full");
  const { refetchInterval } = useMarketPolling("global-index");
  const { data, isLoading } = useQuery({
    queryKey: ["market", "commodities"],
    queryFn: fetchCommodities,
    staleTime: STALE_TIME,
    refetchInterval,
  });

  const groups = useMemo(() => {
    const items = (data?.items ?? []).filter((i) => scope === "full" || i.scope === "core");
    const byCat = new Map<string, { label: string; items: CommodityItem[] }>();
    for (const item of items) {
      const bucket = byCat.get(item.category) ?? { label: item.categoryLabel, items: [] };
      bucket.items.push(item);
      byCat.set(item.category, bucket);
    }
    return CATEGORY_ORDER.map((cat) => ({
      key: cat,
      label: byCat.get(cat)?.label ?? cat,
      items: byCat.get(cat)?.items ?? [],
    })).filter((g) => g.items.length > 0);
  }, [data?.items, scope]);

  return (
    <Card
      title="大宗商品"
      size="small"
      extra={
        <Segmented<"full" | "core">
          size="small"
          value={scope}
          onChange={setScope}
          options={[
            { label: "投资者全览", value: "full" },
            { label: "基础核心", value: "core" },
          ]}
        />
      }
    >
      <FreshnessNote asOf={data?.asOf} />
      {isLoading ? (
        <div className="commodity-grid">
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="commodity-cat-card">
              <Skeleton active paragraph={{ rows: 3 }} />
            </div>
          ))}
        </div>
      ) : groups.length === 0 ? (
        <div className="commodity-empty">暂无大宗商品数据</div>
      ) : (
        <div className="commodity-grid">
          {groups.map((group) => (
            <div key={group.key} className="commodity-cat-card">
              <div className="commodity-cat-card__head">{group.label}</div>
              <div className="commodity-cat-card__rows">
                {group.items.map((item) => {
                  const sparkColor =
                    item.pctChange != null && item.pctChange > 0
                      ? "var(--up)"
                      : item.pctChange != null && item.pctChange < 0
                        ? "var(--down)"
                        : "var(--text-secondary)";
                  return (
                    <div key={item.code} className="commodity-row">
                      <div className="commodity-row__left">
                        <span className="commodity-row__name">{item.name}</span>
                        <span className="commodity-row__venue">{item.venue}</span>
                      </div>
                      <div className="commodity-row__right">
                        {item.spark.length > 2 ? (
                          <span className="commodity-row__spark">
                            <Sparkline
                              values={item.spark}
                              width={52}
                              height={18}
                              color={sparkColor}
                              showEndDot={false}
                            />
                          </span>
                        ) : null}
                        <span className="commodity-row__price num">
                          {formatCommodityPrice(item.price, item.code)}
                        </span>
                        <span className="commodity-row__pct">
                          <DeltaText value={item.pctChange} />
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
