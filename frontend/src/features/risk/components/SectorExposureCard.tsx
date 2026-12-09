import { PieChartOutlined } from "@ant-design/icons";
import type { RiskDashboardOut } from "@/shared/api/risk";
import { fmtRiskPct } from "./RiskCommandBar";

interface SectorExposureCardProps {
  sectorExposures: RiskDashboardOut["sector_exposures"];
}

export function SectorExposureCard({ sectorExposures }: SectorExposureCardProps) {
  return (
    <section className="rk-panel">
      <div className="rk-panel__head">
        <h2 className="rk-panel__title">
          <PieChartOutlined style={{ color: "var(--accent)" }} />
          <span>申万一级行业集中度 vs 上限</span>
        </h2>
        <span className="rk-panel__sub">{sectorExposures.length} 个行业</span>
      </div>

      {sectorExposures.length === 0 ? (
        <div style={{ padding: 24, textAlign: "center", color: "var(--text-secondary)" }}>
          暂无行业暴露数据
        </div>
      ) : (
        <div className="rk-sector-list">
          {sectorExposures.map((s) => {
            const scaleMax = Math.max(100, s.weight_pct, s.cap_pct);
            const fillPct = Math.min(100, (s.weight_pct / scaleMax) * 100);
            const capLeft = Math.min(99, (s.cap_pct / scaleMax) * 100);
            return (
              <div key={s.sector} className="rk-sector-row">
                <div className="rk-sector-row__meta">
                  <span>
                    <strong>{s.sector}</strong>{" "}
                    <span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                      ({s.symbols.join(", ")})
                    </span>
                  </span>
                  <span className="num">
                    <strong style={{ color: s.breached ? "var(--up)" : "var(--text-primary)" }}>
                      {fmtRiskPct(s.weight_pct, false, 1)}
                    </strong>{" "}
                    / {fmtRiskPct(s.cap_pct, false, 0)}
                    {s.breached && (
                      <span className="rk-badge rk-badge--crit" style={{ marginLeft: 6 }}>
                        超限
                      </span>
                    )}
                  </span>
                </div>
                <div className="rk-sector-bar-track">
                  <div
                    className={`rk-sector-bar-fill ${s.breached ? "rk-sector-bar-fill--breached" : ""}`}
                    style={{ width: `${fillPct}%` }}
                  />
                  <div className="rk-sector-bar-cap" style={{ left: `${capLeft}%` }} />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
