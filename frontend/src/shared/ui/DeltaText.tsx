import "./DeltaText.css";

export interface DeltaTextProps {
  value: number | null | undefined;
  suffix?: string;
}

function renderDelta(base: string, value: number | null | undefined, suffix: string) {
  if (value == null || Number.isNaN(value)) return <span className={`${base} delta--flat num`}>--</span>;
  const cls = value > 0 ? "delta--up" : value < 0 ? "delta--down" : "delta--flat";
  const sign = value > 0 ? "+" : value < 0 ? "\u2212" : "";
  return <span className={`${base} ${cls} num`}>{sign}{Math.abs(value).toFixed(2)}{suffix}</span>;
}

export const DeltaText = ({ value, suffix = "%" }: DeltaTextProps) => renderDelta("delta", value, suffix);
export const DeltaAbsText = ({ value, suffix = "" }: DeltaTextProps) => renderDelta("delta-abs", value, suffix);
