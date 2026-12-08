import { useMemo, useState } from "react";
import { Card, Segmented, Space, Spin, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import {
  fetchHeatmapSwL1,
  fetchHeatmapTreemap,
} from "@/shared/api/heatmap";
import { HeatmapTreemap } from "@/features/market/HeatmapTreemap";
import type { HeatmapAreaKey } from "@/features/market/heatmapTree";
import { FreshnessNote } from "@/shared/ui";
import { SectorHeatmap } from "./SectorHeatmap";

export interface MarketHeatmapCardProps {
  previousDate?: string | null;
}

/**
 * 个股 + 板块热力图集成卡：
 * 默认展示「个股+板块（申万一级分组 Treemap）」，可一键切换「仅行业板块」，
 * 并提供全屏视图入口 `/market/heatmap`。
 */
export function MarketHeatmapCard({ previousDate }: MarketHeatmapCardProps) {
  const navigate = useNavigate();
  const [viewMode, setViewMode] = useState<"stock" | "sector">("stock");
  const [area, setArea] = useState<HeatmapAreaKey>("total_mv");
  const [agg, setAgg] = useState({ rendered: 0, aggregated: 0, groups: 0 });

  const treemap = useQuery({
    queryKey: ["market", "heatmap", "treemap"],
    queryFn: fetchHeatmapTreemap,
    staleTime: 5 * 60 * 1000,
    enabled: viewMode === "stock",
  });
  const swL1 = useQuery({
    queryKey: ["market", "heatmap", "sw-l1"],
    queryFn: fetchHeatmapSwL1,
    staleTime: 24 * 60 * 60 * 1000,
    enabled: viewMode === "stock",
  });

  const swNames = useMemo(
    () => new Map((swL1.data ?? []).map((r) => [r.code, r.name])),
    [swL1.data],
  );
  const conceptNames = useMemo(() => new Map<string, string>(), []);

  if (viewMode === "sector") {
    return (
      <div className="market-heatmap-sector-wrap">
        <SectorHeatmap
          previousDate={previousDate}
          extraPrefix={
            <Segmented<"stock" | "sector">
              size="small"
              value={viewMode}
              onChange={setViewMode}
              options={[
                { label: "个股+板块", value: "stock" },
                { label: "仅行业板块", value: "sector" },
              ]}
            />
          }
        />
      </div>
    );
  }

  const items = treemap.data?.items ?? [];

  return (
    <Card
      title="个股 + 板块热力图"
      size="small"
      extra={
        <Space size={8} wrap>
          <Segmented<"stock" | "sector">
            size="small"
            value={viewMode}
            onChange={setViewMode}
            options={[
              { label: "个股+板块", value: "stock" },
              { label: "仅行业板块", value: "sector" },
            ]}
          />
          <Segmented<HeatmapAreaKey>
            size="small"
            value={area}
            onChange={setArea}
            options={[
              { label: "总市值", value: "total_mv" },
              { label: "成交额", value: "amount" },
            ]}
          />
          <Link to="/market/heatmap" style={{ fontSize: 12 }}>
            全屏热力图 →
          </Link>
        </Space>
      }
    >
      <Spin spinning={treemap.isLoading}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 8,
            marginBottom: 8,
          }}
        >
          <FreshnessNote asOf={treemap.data?.as_of} quality={treemap.data?.as_of_quality} />
          {agg.aggregated > 0 ? (
            <Typography.Text type="secondary" style={{ fontSize: 11.5 }}>
              已展示 {agg.rendered} 只个股 · 其余 {agg.aggregated} 只按行业聚合
            </Typography.Text>
          ) : null}
        </div>
        {items.length > 0 ? (
          <HeatmapTreemap
            items={items}
            group="sw_l1"
            area={area}
            swNames={swNames}
            conceptNames={conceptNames}
            height={360}
            onSymbolClick={(sym) => navigate(`/stock/${sym}`)}
            onAggregated={setAgg}
          />
        ) : !treemap.isLoading ? (
          <div
            style={{
              height: 360,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              color: "var(--text-secondary)",
            }}
          >
            暂无热力图数据
          </div>
        ) : (
          <div style={{ height: 360 }} />
        )}
      </Spin>
    </Card>
  );
}
