import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { THEME_COLORS, type ThemeMode, type ThemePalette } from "@/app/theme";

const STORAGE_KEY = "stockbot-theme";

interface ThemeContextValue {
  mode: ThemeMode;
  toggle: () => void;
  colors: ThemePalette;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function resolveInitialMode(): ThemeMode {
  const bootstrapped = document.documentElement.dataset.theme;
  if (bootstrapped === "light" || bootstrapped === "dark") return bootstrapped;
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "light" || stored === "dark") return stored;
  } catch { /* ignore */ }
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<ThemeMode>(resolveInitialMode);

  useEffect(() => {
    document.documentElement.dataset.theme = mode;
    try { localStorage.setItem(STORAGE_KEY, mode); } catch { /* ignore */ }
  }, [mode]);

  const value = useMemo<ThemeContextValue>(() => ({
    mode, toggle: () => setMode((m) => (m === "dark" ? "light" : "dark")), colors: THEME_COLORS[mode],
  }), [mode]);

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme 必须在 ThemeProvider 内使用");
  return ctx;
}
