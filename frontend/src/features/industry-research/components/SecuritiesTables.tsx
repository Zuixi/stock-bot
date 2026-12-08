import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Alert, Button, Card, Table, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTheme } from "@/app/theme-context";
import { fetchIndustrySecurities, triggerFetchSecurities, type IndustrySecurities, type SecuritySeries } from "@/shared/api/industryResearch";
import { EChart, sparkOption } from "@/shared/ui/EChart";

const NUM_FONT = { fontFamily: '"Bahnschrift","DIN Alternate","Segoe UI",sans-serif' };
const fmt = (v: number | null, d = 2) => (v == null ? "—" : v.toLocaleString("zh-CN", { maximumFractionDigits: d }));

function SecuritiesTable({ data, loading, withSpark, emptyText, error, errorTitle, onRetry }: {
  data?: IndustrySecurities; loading: boolean; withSpark: boolean; emptyText: string;
  error: Error | null; errorTitle: string; onRetry: () => void;
}) {
  const { colors } = useTheme();
  const columns = useMemo<ColumnsType<SecuritySeries>>(() => [
    { title: "代码", key: "ts_code", render: (_, r) => <span className="num" style={NUM_FONT}>{r.tsCode}</span> },
    { title: "名称", key: "name", render: (_, r) => r.name ?? "—" },
    { title: "最新价", key: "close", align: "right", render: (_, r) => <span className="num" style={NUM_FONT}>{fmt(r.latest?.close ?? null)}</span> },
    {
      title: "涨跌幅", key: "change_pct", align: "right",
      render: (_, r) => r.changePct === null
        ? <span className="num" style={{ ...NUM_FONT, color: colors.flat }}>—</span>
        : <span className="num" style={{ ...NUM_FONT, fontWeight: 600, color: r.changePct > 0 ? colors.up : r.changePct < 0 ? colors.down : colors.flat }}>
            {r.changePct > 0 ? "▲" : r.changePct < 0 ? "▼" : ""} {Math.abs(r.changePct).toFixed(2)}%
          </span>,
    },
    { title: "成交量", key: "volume", align: "right", render: (_, r) => <span className="num" style={NUM_FONT}>{fmt(r.latest?.volume ?? null, 0)}</span> },
    ...(withSpark ? [{
      title: "近期走势", key: "spark", width: 150,
      render: (_: unknown, r: SecuritySeries) => {
        const pts = r.series.map((p) => p.close).filter((v): v is number => v !== null);
        return pts.length > 2
          ? <EChart option={sparkOption(pts, r.changePct !== null && r.changePct < 0 ? colors.down : colors.primary)} height={34} silent />
          : <span style={{ color: colors.flat, fontSize: 12 }}>—</span>;
      },
    }] : []),
  ], [withSpark, colors]);

  if (error) return <Alert type="error" showIcon message={errorTitle} description={error.message} action={<a onClick={onRetry} style={{ cursor: "pointer" }}>重试</a>} />;
  return <Table<SecuritySeries> rowKey="tsCode" size="small" loading={loading} columns={columns} dataSource={data?.codes ?? []} pagination={false} locale={{ emptyText }} />;
}

export function SecuritiesTables({ industryKey }: { industryKey: string }) {
  const [fetchError, setFetchError] = useState<string | null>(null);
  const etf = useQuery({ queryKey: ["industry-securities", industryKey, "etf"], queryFn: () => fetchIndustrySecurities(industryKey, "etf"), staleTime: 60_000, refetchOnWindowFocus: false });
  const cb = useQuery({ queryKey: ["industry-securities", industryKey, "cb"], queryFn: () => fetchIndustrySecurities(industryKey, "cb"), staleTime: 60_000, refetchOnWindowFocus: false });
  const trigger = useMutation({
    mutationFn: () => triggerFetchSecurities(industryKey),
    onSuccess: async () => { setFetchError(null); await new Promise((r) => setTimeout(r, 3000)); await Promise.all([etf.refetch(), cb.refetch()]); },
    onError: (err) => setFetchError(err.message),
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {fetchError && <Alert type="error" showIcon message="拉取任务触发失败" description={fetchError} closable onClose={() => setFetchError(null)} />}
      <Card size="small" title="行业 ETF" extra={<Button size="small" loading={trigger.isPending} onClick={() => trigger.mutate()}>拉取数据</Button>}>
        <SecuritiesTable data={etf.data} loading={etf.isLoading} withSpark emptyText="尚未拉取数据 — 点击右上角「拉取数据」回补近一年日线" error={etf.error as Error | null} errorTitle="ETF 数据加载失败" onRetry={() => etf.refetch()} />
      </Card>
      {(cb.data?.codes ?? []).length > 0 && (
        <Card size="small" title="可转债" extra={<Tooltip title="正股为成分股的在市转债，由 registry 维护（cb_basic 核验），退市自动移除"><span style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>在市转债 · registry 维护</span></Tooltip>}>
          <SecuritiesTable data={cb.data} loading={cb.isLoading} withSpark={false} emptyText="尚未拉取数据 — 点击上方「拉取数据」" error={cb.error as Error | null} errorTitle="可转债数据加载失败" onRetry={() => cb.refetch()} />
        </Card>
      )}
    </div>
  );
}
