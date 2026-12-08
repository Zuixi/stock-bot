export const PHASE_LABELS: Record<string, string> = {
  prosperity: "繁荣", recession: "衰退", depression: "萧条", recovery: "复苏",
};

export const PHASE_COLORS: Record<string, string> = {
  prosperity: "#cf1322", recession: "#d48806", depression: "#4e5969", recovery: "#1677ff",
};

export const SIGNAL_TEXT_COLORS: Record<string, string> = {
  买入: "#cf1322", 卖出: "#389e0d", 关注: "#d48806", 空仓: "#8c8c8c",
};

export const phaseLabel = (key: string | null | undefined) => (key ? (PHASE_LABELS[key] ?? key) : null);
