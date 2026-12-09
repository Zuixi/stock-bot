import type {
  StrategyBacktestResponse,
  StrategyConfig,
  StrategyEvaluateResponse,
} from "@/shared/api/strategy";

export interface StrategyReportTabProps {
  config: StrategyConfig;
  onConfigChange?: (next: StrategyConfig) => void;
  evaluateData?: StrategyEvaluateResponse;
  backtestData?: StrategyBacktestResponse;
  backtestLoading: boolean;
  backtestError?: string | null;
  onRunBacktest: () => void;
}

export function StrategyReportTab(_props: StrategyReportTabProps) {
  return null;
}
