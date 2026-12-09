import { useCallback, useState } from "react";

export type DdCheckState = "" | "ok" | "warn";
type StoredMap = Record<string, Record<string, DdCheckState>>;

const STORAGE_KEY = "stockbot-company-dd-checklist";

function loadAll(): StoredMap {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as StoredMap) : {};
  } catch {
    return {};
  }
}

export function useDdChecklist(symbol: string | undefined) {
  const [store, setStore] = useState<StoredMap>(() => loadAll());
  const byKey = symbol ? (store[symbol] ?? {}) : {};

  const cycle = useCallback(
    (dimKey: string) => {
      if (!symbol) return;
      setStore((prev) => {
        const cur = prev[symbol]?.[dimKey] ?? "";
        const next: DdCheckState = cur === "" ? "ok" : cur === "ok" ? "warn" : "";
        const updated: StoredMap = {
          ...prev,
          [symbol]: { ...(prev[symbol] ?? {}), [dimKey]: next },
        };
        try {
          localStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
        } catch {
          // ignore quota errors
        }
        return updated;
      });
    },
    [symbol]
  );

  return { byKey, cycle };
}
