import type { KLinePoint } from "@/shared/types";

export const CHARACTER_WINDOW_BARS = 60;
export const TRADING_DAYS_PER_YEAR = 252;

export interface CharacterStats {
  totalReturn: number;
  annualVol: number;
  maxDrawdown: number;
  trendR2: number;
  maBullish: boolean;
  volumeRatio: number | null;
  windowBars: number;
  asOf: string;
}

const mean = (vs: number[]) => (vs.length ? vs.reduce((a, b) => a + b, 0) / vs.length : 0);
const movingAvg = (vs: number[], n: number) => mean(vs.slice(Math.max(0, vs.length - n)));

function sampleStdev(vs: number[]): number {
  if (vs.length < 2) return 0;
  const avg = mean(vs);
  return Math.sqrt(vs.reduce((s, v) => s + (v - avg) ** 2, 0) / (vs.length - 1));
}

function computeVolumeRatio(volumes: number[]): number | null {
  if (volumes.some((v) => !Number.isFinite(v) || v < 0)) return null;
  const windowMean = mean(volumes);
  return windowMean > 0 ? movingAvg(volumes, 5) / windowMean : null;
}

export function characterStats(bars: KLinePoint[], windowBars = CHARACTER_WINDOW_BARS): CharacterStats | null {
  if (!Number.isInteger(windowBars) || windowBars < 20 || bars.length < windowBars) return null;
  const window = bars.slice(-windowBars);
  if (!window.length) return null;

  const closes: number[] = [];
  const volumes: number[] = [];
  for (const bar of window) {
    if (!Number.isFinite(bar.close) || bar.close <= 0) return null;
    closes.push(bar.close);
    volumes.push(bar.volume);
  }

  const n = closes.length;
  const totalReturn = closes[n - 1] / closes[0] - 1;
  const returns = closes.slice(1).map((c, i) => c / closes[i] - 1);
  const annualVol = sampleStdev(returns) * Math.sqrt(TRADING_DAYS_PER_YEAR);

  let peak = closes[0], maxDrawdown = 0;
  for (const c of closes) {
    if (c > peak) peak = c;
    maxDrawdown = Math.min(maxDrawdown, (c - peak) / peak);
  }

  const meanX = (n - 1) / 2, meanY = mean(closes);
  let sxx = 0, sxy = 0;
  for (let i = 0; i < n; i += 1) {
    const dx = i - meanX;
    sxx += dx * dx;
    sxy += dx * (closes[i] - meanY);
  }
  const slope = sxx > 0 ? sxy / sxx : 0;
  const intercept = meanY - slope * meanX;
  let ssRes = 0, ssTot = 0;
  for (let i = 0; i < n; i += 1) {
    ssRes += (closes[i] - (slope * i + intercept)) ** 2;
    ssTot += (closes[i] - meanY) ** 2;
  }
  const trendR2 = ssTot > 0 ? Math.min(1, Math.max(0, 1 - ssRes / ssTot)) : 0;
  const maBullish = movingAvg(closes, 5) > movingAvg(closes, 10) && movingAvg(closes, 10) > movingAvg(closes, 20);

  return {
    totalReturn,
    annualVol,
    maxDrawdown,
    trendR2,
    maBullish,
    volumeRatio: computeVolumeRatio(volumes),
    windowBars: n,
    asOf: window[n - 1].date,
  };
}
