import { apiGet, apiPatch } from "./client";

export interface ContentEntity {
  entity_type: string;
  entity_id: string;
}

export interface ContentMetric {
  metric_key: string;
  period: string | null;
  value: number | null;
  value_text: string | null;
  unit: string | null;
  source_span: Record<string, unknown>;
}

export interface ContentItem {
  id: number;
  content_type: string;
  source_name: string;
  publisher_tier: string;
  publisher: string | null;
  title: string;
  published_at: string;
  ingested_at: string;
  url: string;
  extracted: Record<string, unknown>;
  review_status: string;
  user_state: string | null;
  entities: ContentEntity[];
  metrics: ContentMetric[];
  effective: boolean | null;
  ineffective_reasons: string[];
}

export interface ContentFilters {
  content_type?: string;
  subtype?: string;
  entity_type?: string;
  entity_id?: string;
  status?: string;
  include_ineffective?: boolean;
  limit?: number;
  offset?: number;
}

export type ContentStateStatus = "read" | "processed" | "ignored" | "archived";

export function fetchContent(filters: ContentFilters = {}): Promise<ContentItem[]> {
  return apiGet<ContentItem[]>("/api/v1/content", { ...filters });
}

export async function updateContentState(id: number, status: ContentStateStatus): Promise<void> {
  await apiPatch<unknown>(`/api/v1/content/${id}/state`, { status });
}
