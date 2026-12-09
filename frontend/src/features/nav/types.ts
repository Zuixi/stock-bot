import type { ReactNode } from "react";

export type NavCountKind = "ingested" | "curated";

export interface NavBadge {
  count: number;
  countKind: NavCountKind;
}

export interface NavNode {
  key: string;
  title: string;
  path?: string;
  badge?: NavBadge;
  meta?: string;
  icon?: ReactNode;
  children?: NavNode[];
}

export type NavVisibility =
  | { kind: "public" }
  | { kind: "authenticated" }
  | { kind: "permission"; permission: string };

export interface NavItem {
  nav: NavNode;
  visibility: NavVisibility;
}
