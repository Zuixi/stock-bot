import type { RiskDashboardOut, RiskDataSource } from "@/shared/api/risk";
import { CorrelationHeatmapCard } from "./CorrelationHeatmapCard";
import { RiskSectionGuard } from "./RiskSectionGuard";
import { SectorExposureCard } from "./SectorExposureCard";
import { StressTestPanel } from "./StressTestPanel";
import { WhatIfSimulatorCard } from "./WhatIfSimulatorCard";

interface RiskPortfolioViewProps {
  dashboard: RiskDashboardOut;
  source: RiskDataSource;
}

export function RiskPortfolioView({ dashboard, source }: RiskPortfolioViewProps) {
  return (
    <div className="rk-shell">
      <RiskSectionGuard title="事前开仓试算器" resetKey={`whatif:${source}`}>
        <WhatIfSimulatorCard dashboard={dashboard} source={source} />
      </RiskSectionGuard>

      <div className="rk-grid-even">
        <RiskSectionGuard title="申万一级行业集中度" resetKey={`sector:${source}`}>
          <SectorExposureCard sectorExposures={dashboard.sector_exposures} />
        </RiskSectionGuard>

        <RiskSectionGuard title="持仓相关性热力矩阵" resetKey={`corr:${source}`}>
          <CorrelationHeatmapCard correlation={dashboard.correlation} />
        </RiskSectionGuard>
      </div>

      <RiskSectionGuard title="情景压力测试" resetKey={`stress:${source}`}>
        <StressTestPanel dashboard={dashboard} source={source} />
      </RiskSectionGuard>
    </div>
  );
}
