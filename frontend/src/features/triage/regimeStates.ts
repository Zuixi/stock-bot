import { REGIME_STATE_ORDER } from "@/shared/api/regime";

export type RegimeStateName = "冰点" | "修复" | "中性" | "亢奋" | "退潮";

export interface RegimeStateMeta {
  readonly token: string;
  readonly shape: string;
}

export const REGIME_STATE_META: Record<RegimeStateName, RegimeStateMeta> = {
  冰点: { token: "var(--regime-cold)", shape: "◆" },
  修复: { token: "var(--regime-warming)", shape: "▲" },
  中性: { token: "var(--regime-neutral)", shape: "■" },
  亢奋: { token: "var(--regime-hot)", shape: "▲" },
  退潮: { token: "var(--regime-cooling)", shape: "▼" },
};

const STATE_CLASS: Record<string, string> = {
  冰点: "regime--cold",
  修复: "regime--warming",
  中性: "regime--neutral",
  亢奋: "regime--hot",
  退潮: "regime--cooling",
};

export const regimeMeta = (state: string): RegimeStateMeta | null =>
  REGIME_STATE_META[state as RegimeStateName] ?? null;

export const regimeClass = (state: string): string => STATE_CLASS[state] ?? "regime--unknown";

export const REGIME_DISPLAY_ORDER: readonly string[] = REGIME_STATE_ORDER;
