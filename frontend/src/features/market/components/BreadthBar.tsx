import "./marketCommon.css";

export interface BreadthBarProps { up: number; down: number; label?: string }

export function BreadthBar({ up, down, label }: BreadthBarProps) {
  const total = up + down;
  const text = label ?? `涨${up} · 跌${down}`;
  return (
    <span className="breadth-bar" data-testid="breadth-bar" title={text} aria-label={text}>
      <span className="breadth-bar__up" style={{ width: `${total > 0 ? (up / total) * 100 : 0}%` }} />
      <span className="breadth-bar__down" style={{ width: `${total > 0 ? (down / total) * 100 : 0}%` }} />
    </span>
  );
}
