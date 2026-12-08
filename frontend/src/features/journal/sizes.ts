import type { JournalPositionSize } from "@/shared/api/journal";

export interface PositionSizeMeta {
  label: string;
  weight: number;
}

export const POSITION_SIZE_META: Record<JournalPositionSize, PositionSizeMeta> = {
  none: { label: "只观察", weight: 0 },
  light: { label: "轻仓", weight: 0.5 },
  normal: { label: "标准", weight: 1 },
  heavy: { label: "重仓", weight: 2 },
};

export const POSITION_SIZE_ORDER: readonly JournalPositionSize[] = ["none", "light", "normal", "heavy"];
export const positionSizeLabel = (size: string) => POSITION_SIZE_META[size as JournalPositionSize]?.label ?? size;
export const positionSizeOf = (size: string | null | undefined) => (size ? size : null);
