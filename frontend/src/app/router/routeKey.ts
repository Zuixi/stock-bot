import { matchPath } from "react-router-dom";
import { getRoutePaths } from "./route-manifest";

const PATTERNS = [...new Set(getRoutePaths())].filter((p) => p.length > 0).sort((a, b) => b.length - a.length);

/**
 * Top-level shell key used by App's RouteErrorBoundary so MainLayout (header +
 * left ModuleSideNav) never unmounts/remounts when navigating between `/market/*`,
 * `/news/*`, or any other MainLayout pages.
 */
export function routePatternKey(pathname: string): string {
  return pathname === "/" ? "/" : "/main";
}

/**
 * Inner Outlet error-boundary key: keeps sibling `/news/*` views and parameterized
 * pages (`/market/rankings/:key`, `/market/hot-sectors/:category`,
 * `/market/sentiment/:metric`) mounted without remount jitter while still resetting
 * caught render errors when navigating to a different module page.
 */
export function routeOutletKey(pathname: string): string {
  if (pathname === "/news" || pathname.startsWith("/news/")) return "/news";
  for (const pattern of PATTERNS) {
    if (matchPath({ path: pattern, end: true }, pathname)) return pattern;
  }
  return pathname;
}
