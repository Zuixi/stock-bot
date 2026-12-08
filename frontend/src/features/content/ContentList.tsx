import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Switch, Tag, message } from "antd";
import { NumberText, StateWrapper } from "@/shared/ui";
import { useAuth } from "@/features/auth/context";
import { fetchContent, updateContentState, type ContentFilters, type ContentItem, type ContentStateStatus } from "@/shared/api/content";
import { ResearchReportDetails } from "./ResearchReportDetails";
import "./ContentList.css";

const SUBTYPE_LABEL: Record<string, string> = { report: "财报", event: "重大事项", equity_change: "股本变动" };
const PERIOD_METRICS = [{ key: "revenue", label: "营业收入" }, { key: "net_profit", label: "净利润" }];
const strField = (item: ContentItem, key: "subtype" | "missing_reason") =>
  typeof item.extracted?.[key] === "string" && item.extracted[key] !== "" ? (item.extracted[key] as string) : null;

function formatPublishedAt(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

export function ContentList({ contentType, emptyText }: { contentType: string; emptyText?: string }) {
  const queryClient = useQueryClient();
  const { isAuthenticated } = useAuth();
  const isReport = contentType === "report";
  const [includeIneffective, setIncludeIneffective] = useState(false);

  const filters = useMemo<ContentFilters>(
    () => ({ content_type: contentType, limit: 30, include_ineffective: isReport && includeIneffective ? true : undefined }),
    [contentType, isReport, includeIneffective]
  );

  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["content", contentType, filters], queryFn: () => fetchContent(filters) });
  const mutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: ContentStateStatus }) => updateContentState(id, status),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["content"] }),
    onError: (err: Error) => message.error(err.message || "状态更新失败"),
  });

  const items = data ?? [];
  const pendingId = mutation.isPending ? mutation.variables?.id : undefined;

  return (
    <StateWrapper
      loading={isLoading} error={error ?? null} empty={items.length === 0}
      emptyText={emptyText ?? (isReport && !includeIneffective ? "暂无有效研报；可打开「显示被过滤的研报」查看被自动判据过滤的条目" : undefined)}
      onRetry={() => void refetch()}
    >
      {isReport && (
        <div className="content-list__toolbar">
          <Switch size="small" checked={includeIneffective} onChange={setIncludeIneffective} data-testid="research-include-ineffective" />
          <span>显示被过滤的研报</span>
          <span className="content-list__toolbar-hint">默认隐藏重复 / 无量化字段 / 行业不相关的条目</span>
        </div>
      )}
      <ul className="content-list">
        {items.map((item) => {
          const subtype = strField(item, "subtype");
          const missingReason = strField(item, "missing_reason");
          const metrics = PERIOD_METRICS.flatMap(({ key, label }) => {
            const metric = item.metrics.find((m) => m.metric_key === key);
            return metric ? [{ label, metric }] : [];
          });
          return (
            <li className={item.effective === false ? "content-list__row content-list__row--ineffective" : "content-list__row"} data-testid="content-row" key={item.id}>
              <div className="content-list__main">
                <a className="content-list__title" data-testid="content-original-link" href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
                <div className="content-list__meta">
                  <span className="content-list__publisher">{item.publisher ?? item.source_name}</span>
                  <time className="content-list__time" dateTime={item.published_at}>{formatPublishedAt(item.published_at)}</time>
                  {subtype && <Tag className="content-list__tag" bordered={false}>{SUBTYPE_LABEL[subtype] ?? subtype}</Tag>}
                </div>
                {isReport ? <ResearchReportDetails item={item} /> : (
                  <>
                    {missingReason && <p className="content-list__missing">{missingReason}</p>}
                    {metrics.length > 0 && (
                      <dl className="content-list__metrics">
                        {metrics.map(({ label, metric }) => (
                          <div className="content-list__metric" key={metric.metric_key}>
                            <dt className="content-list__metric-label">{label}</dt>
                            <dd className="content-list__metric-value">
                              <span className="content-list__metric-period">{metric.period ?? "—"}</span>
                              <span className="content-list__metric-num">
                                {metric.value == null ? "—" : <><NumberText value={metric.value} unit="cap" /> 元</>}
                              </span>
                            </dd>
                          </div>
                        ))}
                      </dl>
                    )}
                  </>
                )}
              </div>
              {isAuthenticated && (
                <div className="content-list__actions">
                  {(["read", "ignored"] as const).map((status) => (
                    <Button key={status} size="small" loading={pendingId === item.id} onClick={() => mutation.mutate({ id: item.id, status })}>
                      {status === "read" ? "已读" : "忽略"}
                    </Button>
                  ))}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </StateWrapper>
  );
}
