import { message } from "antd";

export interface RecoveryStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export const RELOAD_FLAG_KEY = "stockbot:chunk-reloaded";
const RELOAD_NOTICE = "页面版本已更新，正在刷新…";
const MANUAL_REFRESH_NOTICE = "页面版本仍是旧版，请手动刷新（Ctrl+F5 / Cmd+Shift+R）";

const CHUNK_FAILURE_PATTERNS: readonly RegExp[] = [
  /dynamically imported module/i,
  /error loading dynamically imported module/i,
  /importing a module script failed/i,
  /unable to preload (css|script)/i,
  /(chunk|module) load failed/i,
  /loading chunk \S+ failed/i,
];

export function shouldReload(storage: RecoveryStorage | null | undefined): boolean {
  if (!storage) return true;
  try { const flag = storage.getItem(RELOAD_FLAG_KEY); return flag === null || flag === ""; }
  catch { return true; }
}

export function markReloaded(storage: RecoveryStorage | null | undefined): void {
  if (!storage) return;
  try { storage.setItem(RELOAD_FLAG_KEY, "1"); } catch { /* ignore */ }
}

export function isChunkLoadFailure(error: unknown): boolean {
  const text = error instanceof Error ? `${error.name}: ${error.message}` : String(error ?? "");
  return CHUNK_FAILURE_PATTERNS.some((p) => p.test(text));
}

const browserSessionStorage = (): RecoveryStorage | null => {
  try { return typeof window === "undefined" ? null : window.sessionStorage; } catch { return null; }
};

let handling = false;
let manualNoticeShown = false;

function handleChunkFailure(storage: RecoveryStorage | null, reason?: unknown): "reloaded" | "manual" | "ignored" {
  if (handling) return "ignored";
  handling = true;
  console.error("[chunk-recovery] 分块加载失败（多为前端已重新部署、当前标签页仍是旧版本）：", reason);
  if (shouldReload(storage)) {
    message.warning(RELOAD_NOTICE);
    markReloaded(storage);
    window.location?.reload();
    return "reloaded";
  }
  if (!manualNoticeShown) {
    manualNoticeShown = true;
    message.error({ content: MANUAL_REFRESH_NOTICE, duration: 0 });
  }
  return "manual";
}

function onVitePreloadError(event: Event): void {
  event.preventDefault();
  handleChunkFailure(browserSessionStorage(), (event as Event & { payload?: unknown }).payload ?? event);
}

function onUnhandledRejection(event: PromiseRejectionEvent): void {
  if (isChunkLoadFailure(event.reason)) handleChunkFailure(browserSessionStorage(), event.reason);
}

export function installChunkErrorRecovery(): void {
  if (typeof window === "undefined") return;
  window.addEventListener("vite:preloadError", onVitePreloadError);
  window.addEventListener("unhandledrejection", onUnhandledRejection);
}

installChunkErrorRecovery();
