import { Tooltip } from "antd";
import { useTheme } from "@/app/theme-context";
import { formatCnDate } from "@/shared/ui";
import { CHARACTER_WINDOW_BARS, type CharacterStats } from "../lib/characterStats";
import type { CharacterStatsState } from "../hooks/useCharacterStats";
import "./stock-detail.css";

interface ChipDef { key: string; label: string; value: string; tip: string; colored?: boolean; }

const CHARACTER_ROW_MIN_HEIGHT = 93;
const SKELETON_CHIP_LABELS: Array<string | null> = [`近${CHARACTER_WINDOW_BARS}日`, "年化波动", "最大回撤", "趋势 R²", null, "量能"];

const formatPct = (ratio: number, digits = 1, signed = false) => {
  const pct = ratio * 100;
  return `${signed && pct > 0 ? "+" : ""}${pct.toFixed(digits)}%`;
};

function plainReading(s: CharacterStats): string {
  const parts = [
    s.totalReturn > 0.01 ? `窗口内整体上行 ${formatPct(s.totalReturn)}`
      : s.totalReturn < -0.01 ? `窗口内整体下行 ${formatPct(s.totalReturn)}` : "窗口内基本横盘",
    s.annualVol >= 0.45 ? "波动偏大" : s.annualVol >= 0.25 ? "波动中等" : "波动偏小",
    s.maxDrawdown <= -0.25 ? "期间回撤较深" : s.maxDrawdown <= -0.1 ? "期间回撤中等" : "期间回撤较浅",
    s.trendR2 >= 0.5 ? "走势接近一条直线" : s.trendR2 < 0.2 ? "走势比较反复" : "走势有一定方向性",
    s.maBullish ? "均线呈多头排列" : "均线未成多头排列",
  ];
  if (s.volumeRatio !== null) {
    parts.push(
      s.volumeRatio >= 1.5 ? "最近 5 日量能明显放大"
        : s.volumeRatio >= 1.1 ? "最近 5 日量能温和放大"
        : s.volumeRatio <= 0.7 ? "最近 5 日量能萎缩" : "最近 5 日量能与窗口平均相当"
    );
  }
  return `${parts.join("，")}。`;
}

export function CharacterFacts({ stats: state }: { stats: CharacterStatsState }) {
  const { colors } = useTheme();
  const stats = state.stats;

  if (state.isError) {
    return (
      <div className="character-facts" data-testid="character-facts-error" style={{ minHeight: CHARACTER_ROW_MIN_HEIGHT }}>
        <div className="character-facts__chips">
          <span className="character-facts__chip" style={{ color: colors.textSecondary }}>加载失败</span>
          <button
            type="button"
            data-testid="character-facts-retry"
            onClick={state.retry}
            style={{ padding: 0, border: 0, background: "none", fontSize: 12, lineHeight: "18px", color: colors.accent, cursor: "pointer" }}
          >
            重试
          </button>
        </div>
      </div>
    );
  }

  if (!stats) {
    if (!state.isLoading) return null;
    return (
      <div className="character-facts" data-testid="character-facts-loading" aria-busy="true" style={{ minHeight: CHARACTER_ROW_MIN_HEIGHT }}>
        <div className="character-facts__chips">
          {SKELETON_CHIP_LABELS.map((label, i) => (
            <span className="character-facts__chip" key={label ?? `chip-${i}`}>
              {label && <span className="character-facts__label">{label}</span>}
              <span className="character-facts__value num" style={{ color: colors.flat }}>--</span>
            </span>
          ))}
        </div>
        <p className="character-facts__reading">--</p>
      </div>
    );
  }

  const trendColor = Math.abs(stats.totalReturn) < 1e-9 ? colors.flat : stats.totalReturn > 0 ? colors.up : colors.down;
  const chips: ChipDef[] = [
    { key: "totalReturn", label: `近${stats.windowBars}日`, value: formatPct(stats.totalReturn, 1, true), tip: "窗口内最后一个收盘价相对第一个收盘价的涨跌（前复权日线，与上方 K 线同源）", colored: true },
    { key: "annualVol", label: "年化波动", value: formatPct(stats.annualVol), tip: "日收益的样本标准差 × √252（年化按 252 个交易日）" },
    { key: "maxDrawdown", label: "最大回撤", value: formatPct(stats.maxDrawdown), tip: "窗口内从任一高点到之后最低点的最大跌幅，恒 ≤ 0（0 表示期间没有回撤）" },
    { key: "trendR2", label: "趋势 R²", value: stats.trendR2.toFixed(2), tip: "收盘价对时间序号做最小二乘直线回归的决定系数：1 = 完美直线，0 = 看不出趋势（完全横盘记 0）" },
    { key: "maBullish", label: "", value: stats.maBullish ? "均线多头" : "均线未成多头", tip: "MA5 > MA10 > MA20（窗口末尾 20 根收盘价的简单移动平均）" },
    ...(stats.volumeRatio !== null ? [{
      key: "volumeRatio", label: "量能", value: `${stats.volumeRatio.toFixed(1)}×`, tip: "最近 5 日均量 ÷ 整窗口均量：1.0× = 与窗口平均持平，>1 放量，<1 缩量",
    }] : []),
  ];

  return (
    <div className="character-facts" data-testid="character-facts" style={{ minHeight: CHARACTER_ROW_MIN_HEIGHT }}>
      <div className="character-facts__chips">
        {chips.map((c) => (
          <Tooltip key={c.key} title={c.tip}>
            <span className="character-facts__chip" data-fact={c.key}>
              {c.label && <span className="character-facts__label">{c.label}</span>}
              <span className="character-facts__value num" style={c.colored ? { color: trendColor } : undefined}>{c.value}</span>
            </span>
          </Tooltip>
        ))}
      </div>
      <p className="character-facts__reading">
        {plainReading(stats)}
        <span className="character-facts__asof">（窗口截至 {formatCnDate(stats.asOf)}）</span>
      </p>
    </div>
  );
}
