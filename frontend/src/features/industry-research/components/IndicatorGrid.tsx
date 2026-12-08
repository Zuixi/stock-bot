import { useTheme } from "@/app/theme-context";
import type { MetricLatest } from "@/shared/api/industryResearch";

const NUM_FONT = '"Bahnschrift","DIN Alternate","Segoe UI",sans-serif';
const FREQ: Record<string, string> = { daily: "日度", weekly: "周度", monthly: "月度", quarterly: "季度", yearly: "年度" };
const formatValue = (v: number) => v.toLocaleString("zh-CN", { maximumFractionDigits: Math.abs(v) >= 10000 ? 0 : 2 });

export function IndicatorGrid({ metrics }: { metrics: MetricLatest[] }) {
  const { colors } = useTheme();
  return (
    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 12 }}>
      {metrics.map((m) => (
        <div key={m.metricKey} style={{ background: "var(--bg-panel)", border: "1px solid var(--border)", borderRadius: 8, padding: "9px 12px", transition: "border-color .2s" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12, color: "var(--text-secondary)" }}>
            <span>{m.name}</span>
            {m.freq && <span style={{ fontSize: 10.5, color: "var(--text-secondary)" }}>{FREQ[m.freq] ?? m.freq}</span>}
          </div>
          <div style={{ display: "flex", alignItems: "baseline", gap: 4, marginTop: 3 }}>
            <span className="num" style={{ fontFamily: NUM_FONT, fontWeight: 700, fontSize: 18, color: m.value !== null ? "var(--text-primary)" : colors.flat }}>
              {m.value !== null ? formatValue(m.value) : "—"}
            </span>
            {m.unit && <span style={{ fontSize: 11, color: "var(--text-secondary)" }}>{m.unit}</span>}
            <span style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 6 }}>
              {m.warn && (
                <span
                  style={{
                    fontSize: 10.5, fontWeight: 600, padding: "0 5px", borderRadius: 4,
                    border: `1px solid ${m.warnSeverity === "danger" ? "#ffccc7" : "#ffe58f"}`,
                    background: m.warnSeverity === "danger" ? "#fff1f0" : "#fffbe6",
                    color: m.warnSeverity === "danger" ? "#cf1322" : "#d48806",
                  }}
                >
                  {m.warn}
                </span>
              )}
              {m.delta && m.delta.direction !== "flat" && Number.isFinite(m.delta.pct) && (
                <span style={{ fontFamily: NUM_FONT, fontWeight: 600, fontSize: 12, color: m.delta.direction === "up" ? colors.up : colors.down }}>
                  {m.delta.direction === "up" ? "▲" : "▼"}{Math.abs(Number(m.delta.pct)).toFixed(2)}%
                </span>
              )}
            </span>
          </div>
        </div>
      ))}
    </div>
  );
}
