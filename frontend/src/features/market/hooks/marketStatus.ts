export type MarketStatus = "open" | "preopen" | "closed";

const SHANGHAI_CLOCK = new Intl.DateTimeFormat("en-US", {
  timeZone: "Asia/Shanghai", weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false,
});

export function marketStatus(now: Date = new Date()): MarketStatus {
  const parts = SHANGHAI_CLOCK.formatToParts(now);
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find((p) => p.type === type)?.value ?? "";
  const weekday = part("weekday");
  if (weekday === "Sat" || weekday === "Sun") return "closed";
  const minuteOfDay = (Number(part("hour")) % 24) * 60 + Number(part("minute"));
  return minuteOfDay < 9 * 60 + 30 ? "preopen" : minuteOfDay < 15 * 60 ? "open" : "closed";
}
