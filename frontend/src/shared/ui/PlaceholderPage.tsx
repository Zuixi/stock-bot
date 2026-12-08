import { useLocation, useParams, useSearchParams } from "react-router-dom";
import { SectionCard } from "@/shared/ui";
import { PlaceholderNotice } from "./PlaceholderNotice";

export interface PlaceholderPageProps {
  title: string;
  hint?: string;
  highlightQueryKeys?: string[];
}

export function PlaceholderPage({ title, hint, highlightQueryKeys }: PlaceholderPageProps) {
  const { pathname } = useLocation();
  const params = useParams();
  const [searchParams] = useSearchParams();
  const paramEntries = Object.entries(params).filter(([, v]) => v);
  const queryEntries = [...searchParams.entries()];

  return (
    <SectionCard id={`placeholder-${title}`} title={title}>
      <PlaceholderNotice title={title} hint={hint} path={pathname} />
      <div style={{ marginTop: 12, fontSize: 12, color: "var(--text-secondary)", textAlign: "center" }}>
        <div>当前路径：<code data-testid="placeholder-pathname">{pathname}</code></div>
        {paramEntries.length > 0 && (
          <div>路径参数：{paramEntries.map(([k, v]) => <code key={k} style={{ marginInlineStart: 6 }}>{k}={v}</code>)}</div>
        )}
        {queryEntries.length > 0 && (
          <div>
            查询参数：
            {queryEntries.map(([k, v]) => (
              <code key={k} style={{ marginInlineStart: 6 }} data-highlighted={highlightQueryKeys?.includes(k) ? "true" : undefined}>{k}={v}</code>
            ))}
          </div>
        )}
      </div>
    </SectionCard>
  );
}
