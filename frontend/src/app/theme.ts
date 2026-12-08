import { theme } from "antd";
import type { ThemeConfig } from "antd";

export type ThemeMode = "light" | "dark";

export interface ThemePalette {
  bgPage: string;
  bgPanel: string;
  bgElevated: string;
  border: string;
  textPrimary: string;
  textSecondary: string;
  accent: string;
  up: string;
  down: string;
  flat: string;
  primary: string;
  hover: string;
  "sent-extreme-cold": string;
  "sent-extreme-hot": string;
  "regime-cold": string;
  "regime-warming": string;
  "regime-neutral": string;
  "regime-hot": string;
  "regime-cooling": string;
  mag: [string, string, string, string, string];
}

export const THEME_COLORS: Record<ThemeMode, ThemePalette> = {
  light: {
    bgPage: "#ffffff", bgPanel: "#f8f9fd", bgElevated: "#ffffff", border: "#e0e3eb",
    textPrimary: "#131722", textSecondary: "#6a6d78", accent: "#2962ff",
    up: "#c62828", down: "#0a7d5f", flat: "#6a6d78", primary: "#2962ff",
    hover: "rgba(41, 98, 255, 0.06)",
    "sent-extreme-cold": "#5b4bd6", "sent-extreme-hot": "#a35f00",
    "regime-cold": "#3B5BA9", "regime-warming": "#226E7C", "regime-neutral": "#6A6D78", "regime-hot": "#A25910", "regime-cooling": "#7A4FA3",
    mag: ["#eef1f6", "#e2e7f0", "#cfd7e5", "#a9b5c9", "#75859f"],
  },
  dark: {
    bgPage: "#131722", bgPanel: "#1e222d", bgElevated: "#232837", border: "#2a2e39",
    textPrimary: "#d1d4dc", textSecondary: "#787b86", accent: "#2962ff",
    up: "#f2555a", down: "#0aa088", flat: "#787b86", primary: "#2962ff",
    hover: "rgba(41, 98, 255, 0.12)",
    "sent-extreme-cold": "#8b7cff", "sent-extreme-hot": "#ffb020",
    "regime-cold": "#93A9E8", "regime-warming": "#5FBFCB", "regime-neutral": "#A6A9B4", "regime-hot": "#E39A4F", "regime-cooling": "#B79BD8",
    mag: ["#1e222d", "#262c3a", "#313a4d", "#3f4a61", "#4c5872"],
  },
};

export function buildAntdTheme(mode: ThemeMode): ThemeConfig {
  const t = THEME_COLORS[mode];
  return {
    algorithm: mode === "dark" ? theme.darkAlgorithm : theme.defaultAlgorithm,
    token: {
      colorPrimary: t.accent, borderRadius: 6, fontSize: 14, fontFamily: "var(--font-ui)",
      colorBgBase: t.bgPage, colorBgContainer: t.bgPanel, colorBgElevated: t.bgElevated,
      colorBorder: t.border, colorText: t.textPrimary, colorTextSecondary: t.textSecondary,
    },
    components: { Layout: { headerBg: t.bgPanel, siderBg: t.bgPanel } },
  };
}

export const COLORS = THEME_COLORS.light;
