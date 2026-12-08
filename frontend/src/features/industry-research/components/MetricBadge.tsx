import type { CSSProperties } from "react";
import { Tooltip } from "antd";
import type { AsOfSource } from "@/shared/api/industryResearch";

const FREQ_LABELS: Record<string, string> = {
  daily: "日度", weekly: "周度", monthly: "月度", quarterly: "季度", yearly: "年度",
};
const SOURCE_LABELS: Record<string, string> = {
  manual: "人工", stats_gov: "统计局", caaa: "协会", xuantan: "玄田",
  akshare_soozhu: "搜猪网", akshare_sina: "新浪", derived: "派生", mock: "演示数据",
};

export interface MetricBadgeData {
  source: string | null;
  asOf: string | null;
  asOfSource: AsOfSource | null;
  freq: string | null;
  caliberVersion: string | null;
  caliberVersionRegistered: string | null;
}

const chip = (color: string, bg: string, border: string): CSSProperties => ({
  fontSize: 10.5, lineHeight: 1, padding: "3px 6px", borderRadius: 4,
  color, background: bg, border: `1px solid ${border}`, whiteSpace: "nowrap", cursor: "help",
});

export function MetricBadge({
  source, asOf, asOfSource, freq, caliberVersion, caliberVersionRegistered, showCaliber = false,
}: MetricBadgeData & { showCaliber?: boolean }) {
  const isRealPit = asOfSource === "published_at";
  const mismatch = caliberVersion !== null && caliberVersionRegistered !== null && caliberVersion !== caliberVersionRegistered;

  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
      {source && (
        <Tooltip title={`数据源：${source}`}>
          <span style={chip("#6b7686", "#f7f8fa", "#e5e9ef")}>{SOURCE_LABELS[source] ?? source}</span>
        </Tooltip>
      )}
      {asOf && (
        <Tooltip
          title={
            isRealPit
              ? `实际可得日（PIT，published_at）：${asOf}`
              : asOfSource === "period"
                ? `实际可得日未登记，展示的是口径日期（period）：${asOf} —— 规则/回测不得引用`
                : `日期：${asOf}`
          }
        >
          <span style={chip(isRealPit ? "#1256c4" : "#8c6a00", isRealPit ? "#e8f1ff" : "#fffbe6", isRealPit ? "#b8d4ff" : "#ffe58f")}>
            {isRealPit ? "" : "口径 "}{asOf}
          </span>
        </Tooltip>
      )}
      {freq && (
        <Tooltip title={`频率：${FREQ_LABELS[freq] ?? freq}`}>
          <span style={chip("#5b4fc4", "#f5f3ff", "#ddd6fe")}>{FREQ_LABELS[freq] ?? freq}</span>
        </Tooltip>
      )}
      {showCaliber && caliberVersion && (
        <Tooltip
          title={
            mismatch
              ? `行上口径 ${caliberVersion} ≠ registry 当前口径 ${caliberVersionRegistered}（上游口径断点）`
              : `口径版本：${caliberVersion}`
          }
        >
          <span style={chip(mismatch ? "#a8071a" : "#1f6d45", mismatch ? "#fff1f0" : "#ecfdf3", mismatch ? "#ffa39e" : "#b7ebc9")}>
            {caliberVersion}
          </span>
        </Tooltip>
      )}
    </span>
  );
}
