import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { customTagSuffix, fetchSwIndustryTree } from "@/shared/api/swIndustry";
import type { PanoramaIndustry } from "@/shared/api/panorama";
import { useMarketPolling } from "../hooks/useMarketPolling";
import "./marketCommon.css";

const QUANTILES = [0.2, 0.4, 0.6, 0.8] as const;

function magThresholds(counts: number[]): number[] {
  const sorted = [...counts].sort((a, b) => a - b);
  return sorted.length ? QUANTILES.map((q) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))]) : [];
}

function magLevelOf(count: number, thresholds: number[]): number {
  return thresholds.reduce((lvl, t) => lvl + (count > t ? 1 : 0), 0);
}

export function SwIndustryGrid({ fallback = "暂无申万行业数据", industries: panoIndustries }: {
  fallback?: string; industries?: PanoramaIndustry[];
}) {
  const { refetchInterval } = useMarketPolling();
  const { data, isLoading } = useQuery({
    queryKey: ["market", "sw-industry-tree"],
    queryFn: fetchSwIndustryTree,
    refetchInterval,
  });

  if (isLoading) {
    return (
      <div className="sw-grid" aria-hidden>
        {Array.from({ length: 18 }, (_, i) => <div key={i} className="sw-skeleton" style={{ height: 76 }} />)}
      </div>
    );
  }
  const industries = data ?? [];
  if (!industries.length) return <div className="sw-fallback">{fallback}</div>;

  const thresholds = magThresholds(industries.map((i) => i.officialCount));
  const panoByCode = new Map((panoIndustries ?? []).map((p) => [p.code, p]));

  return (
    <div className="sw-grid">
      {industries.map((ind) => {
        const pano = panoByCode.get(ind.code);
        const suffix = customTagSuffix(ind);
        const title = `${ind.officialCount ?? ind.stockCount} 只个股 · ${ind.children.length} 个二级行业`
          + (pano?.pctChg != null ? ` · 今日 ${pano.pctChg > 0 ? "+" : ""}${pano.pctChg.toFixed(2)}%` : "")
          + (pano?.rankDelta != null ? ` · 排名 ${pano.rankDelta > 0 ? "+" : ""}${pano.rankDelta}` : "")
          + (suffix ? ` · ${suffix}` : "");
        return (
          <Link key={ind.code} to={`/market/industry/${ind.code}`} className={`sw-cell sw-cell--mag-${magLevelOf(ind.officialCount, thresholds)}`} title={title}>
            <span className="sw-name">{ind.name}</span>
            {pano?.pctChg != null ? (
              <span className={`sw-pct num ${pano.pctChg >= 0 ? "up" : "down"}`}>
                {pano.pctChg > 0 ? "+" : ""}{pano.pctChg.toFixed(1)}%
              </span>
            ) : null}
            <span className="sw-count num">{ind.officialCount ?? ind.stockCount} 只 · {ind.children.length} 个二级</span>
          </Link>
        );
      })}
    </div>
  );
}
