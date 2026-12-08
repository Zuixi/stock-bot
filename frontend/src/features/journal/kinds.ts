import type { JournalKind } from "@/shared/api/journal";

export interface KindMeta {
  label: string;
  countsOutcome: boolean;
}

export const KIND_META: Record<JournalKind, KindMeta> = {
  watch: { label: "观察", countsOutcome: true },
  buy: { label: "买", countsOutcome: true },
  sell: { label: "卖", countsOutcome: true },
  pass: { label: "放弃", countsOutcome: false },
  hold: { label: "持有", countsOutcome: true },
};

export const KIND_ORDER: readonly JournalKind[] = ["watch", "buy", "sell", "pass", "hold"];
export const kindLabel = (kind: string) => KIND_META[kind as JournalKind]?.label ?? kind;
export const kindCountsOutcome = (kind: string) => KIND_META[kind as JournalKind]?.countsOutcome ?? true;
