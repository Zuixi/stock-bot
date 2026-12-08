import type { ThemePalette } from "@/app/theme";

export type EventKind = "announcement" | "dragon-tiger" | "block-trade" | "share-float" | "repurchase";
export interface StockEvent { kind: EventKind; date: string; }
export interface EventMarker { date: string; label: string; color: string; }

export const EVENT_KIND_LABELS: Record<EventKind, string> = {
  announcement: "公告", "dragon-tiger": "龙虎榜", "block-trade": "大宗", "share-float": "解禁", repurchase: "回购",
};
export const EVENT_KIND_PRIORITY: readonly EventKind[] = [
  "announcement", "dragon-tiger", "block-trade", "share-float", "repurchase",
];
export const MAX_EVENT_BUBBLES = 8;

type PaletteSlot = Exclude<keyof ThemePalette, "mag">;
export const EVENT_MARKER_COLOR_SLOTS: Record<EventKind, PaletteSlot> = {
  announcement: "primary",
  "dragon-tiger": "regime-hot",
  "block-trade": "regime-cooling",
  "share-float": "sent-extreme-hot",
  repurchase: "regime-cold",
};

export function eventMarkerPalette(colors: ThemePalette): Record<EventKind, string> {
  const out = {} as Record<EventKind, string>;
  for (const kind of EVENT_KIND_PRIORITY) out[kind] = colors[EVENT_MARKER_COLOR_SLOTS[kind]];
  return out;
}

export const indexOfDate = (dates: string[], date: string) => dates.indexOf(date);

export function toEventMarkers(
  events: StockEvent[],
  dates: string[],
  palette: Record<EventKind, string>,
  maxBubbles = MAX_EVENT_BUBBLES,
): EventMarker[] {
  const limit = Number.isFinite(maxBubbles) ? Math.max(0, Math.floor(maxBubbles)) : 0;
  if (!limit || !events.length || !dates.length) return [];

  const orderOf = new Map<string, number>();
  dates.forEach((d, i) => { if (!orderOf.has(d)) orderOf.set(d, i); });

  const byDate = new Map<string, StockEvent[]>();
  for (const ev of events) {
    if (!orderOf.has(ev.date)) continue;
    const group = byDate.get(ev.date);
    if (group) group.push(ev);
    else byDate.set(ev.date, [ev]);
  }
  if (!byDate.size) return [];

  return [...byDate.keys()]
    .sort((a, b) => (orderOf.get(a) ?? 0) - (orderOf.get(b) ?? 0))
    .slice(-limit)
    .map((date) => {
      const group = byDate.get(date)!;
      const dominant = EVENT_KIND_PRIORITY.find((k) => group.some((e) => e.kind === k)) ?? group[0].kind;
      const base = EVENT_KIND_LABELS[dominant];
      return { date, label: group.length > 1 ? `${base}+${group.length - 1}` : base, color: palette[dominant] };
    });
}
