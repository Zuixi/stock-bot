import { matchPath } from "react-router-dom";
import { getRoutePaths } from "./route-manifest";

const PATTERNS = [...new Set(getRoutePaths())].filter((p) => p.length > 0).sort((a, b) => b.length - a.length);

export function routePatternKey(pathname: string): string {
  for (const pattern of PATTERNS) {
    if (matchPath({ path: pattern, end: true }, pathname)) return pattern;
  }
  return pathname;
}
