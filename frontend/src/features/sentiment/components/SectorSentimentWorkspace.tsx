import { memo, useCallback, useMemo, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { EChart } from "@/shared/ui/EChart";
import { formatCnDate } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import { fetchSectorSentimentDetail, type SectorSentimentItem, type SectorSentimentList } from "../api";
import { fmtNum, fmtSigned } from "../metricFormat";

type SectorSeriesField = "score" | "amountSharePct" | "advanceRatio" | "aboveMa20Ratio" | "avgTurnoverRate";

const FIELD_META: Record<SectorSeriesField, { label: string; unit: string }> = {
  score: { label: "板块综合情绪", unit: "分" },
  amountSharePct: { label: "成交占比(拥挤度)", unit: "%" },
  advanceRatio: { label: "上涨家数占比", unit: "%" },
  aboveMa20Ratio: { label: "站上MA20占比", unit: "%" },
  avgTurnoverRate: { label: "平均自由流通换手率", unit: "%" },
};

function toneOfScore(score: number | null): string {
  if (score == null) return "neutral";
  if (score >= 80) return "hot";
  if (score >= 60) return "warming";
  if (score <= 20) return "cold";
  return "neutral";
}

export interface SectorSentimentWorkspaceProps {
  sectorList?: SectorSentimentList | null;
  listLoading: boolean;
  selectedCode: string;
  onSelectSector: (code: string) => void;
  onDrillStock: (symbol: string) => void;
}

const SectorTile = memo(function SectorTile({
  sec,
  active,
  onSelect,
  onPrefetch,
}: {
  sec: SectorSentimentItem;
  active: boolean;
  onSelect: (code: string) => void;
  onPrefetch: (code: string) => void;
}) {
  const timer = useRef<number | null>(null);
  const tone = toneOfScore(sec.score);
  return (
    <button
      type="button"
      className={`sent-heat-cell sent-heat-cell--${tone}${active ? " sent-heat-cell--active" : ""}`}
      data-testid={`sentiment-sector-card-${sec.industryCode}`}
      onClick={() => onSelect(sec.industryCode)}
      onMouseEnter={() => {
        timer.current = window.setTimeout(() => onPrefetch(sec.industryCode), 120);
      }}
      onMouseLeave={() => {
        if (timer.current != null) {
          window.clearTimeout(timer.current);
          timer.current = null;
        }
      }}
    >
      <div className="sent-heat-cell__top">
        <span>{sec.industryName}</span>
        <strong className="num">{fmtNum(sec.score, 1)}</strong>
      </div>
      <div className="sent-heat-cell__sub num">
        占比 {fmtNum(sec.amountSharePct, 1, "%")} · {fmtSigned(sec.pctChgAvg, 2, "%")}
      </div>
      <div className="sent-heat-cell__tag">
        {sec.turningSignal ?? sec.regimeTag}
      </div>
    </button>
  );
});

export function SectorSentimentWorkspace({
  sectorList,
  listLoading,
  selectedCode,
  onSelectSector,
  onDrillStock,
}: SectorSentimentWorkspaceProps) {
  const { colors } = useTheme();
  const queryClient = useQueryClient();
  const [field, setField] = useState<SectorSeriesField>("score");

  const prefetchSector = useCallback(
    (code: string) => {
      void queryClient.prefetchQuery({
        queryKey: ["sentiment", "sector-detail", code],
        queryFn: () => fetchSectorSentimentDetail(code, 120),
        staleTime: 10 * 60_000,
      });
    },
    [queryClient],
  );

  const items = sectorList?.items ?? [];
  const activeCode = selectedCode || items[0]?.industryCode || "";

  const detailQuery = useQuery({
    queryKey: ["sentiment", "sector-detail", activeCode],
    queryFn: () => fetchSectorSentimentDetail(activeCode, 120),
    enabled: Boolean(activeCode),
    placeholderData: keepPreviousData,
    staleTime: 10 * 60_000,
  });

  const series = detailQuery.data?.series ?? [];
  const summary = detailQuery.data?.summary ?? items.find((i) => i.industryCode === activeCode) ?? null;

  const chartOption = useMemo(() => {
    const periods = series.map((p) => p.tradeDate);
    const values = series.map((p) => p[field]);
    const meta = FIELD_META[field];
    return {
      animation: false,
      grid: { left: 46, right: 24, top: 24, bottom: 52 },
      tooltip: {
        trigger: "axis",
        formatter: (params: unknown) => {
          const list = params as Array<{ dataIndex: number }>;
          const pt = list?.[0] != null ? series[list[0].dataIndex] : undefined;
          if (!pt) return "";
          const val = pt[field];
          return `<b>${formatCnDate(pt.tradeDate)}</b><br/>${meta.label}：${val == null ? "--" : `${fmtNum(val, 2)}${meta.unit}`}`;
        },
      },
      xAxis: {
        type: "category",
        data: periods,
        boundaryGap: false,
        axisLabel: { formatter: (v: string) => v.slice(5), hideOverlap: true },
      },
      yAxis: { type: "value", scale: true },
      dataZoom: [
        { type: "inside", start: 0, end: 100 },
        { type: "slider", height: 16, bottom: 8 },
      ],
      series: [
        {
          type: "line",
          data: values,
          connectNulls: false,
          showSymbol: false,
          lineStyle: { width: 2, color: colors.accent },
          itemStyle: { color: colors.accent },
          areaStyle: {
            color: {
              type: "linear",
              x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [
                { offset: 0, color: `${colors.accent}2c` },
                { offset: 1, color: `${colors.accent}00` },
              ],
            },
          },
        },
      ],
    };
  }, [series, field, colors]);

  return (
    <div className="sent-scope-view" data-testid="sentiment-sector-workspace">
      <section className="sent-card">
        <header className="sent-card__head">
          <h3 className="sent-module__title">申万一级行业情绪拥挤度矩阵</h3>
          <span className="sent-card__meta num">
            {sectorList?.asOf ? `截至 ${formatCnDate(sectorList.asOf)}` : ""}
            {sectorList?.top5ConcentrationPct != null
              ? ` · Top 5 行业成交集中度 ${fmtNum(sectorList.top5ConcentrationPct, 1, "%")}`
              : ""}
          </span>
        </header>
        {listLoading ? (
          <p className="sent-trend__state num">正在加载行业情绪矩阵…</p>
        ) : items.length === 0 ? (
          <p className="sent-trend__state">暂无申万一级行业行情聚合数据。</p>
        ) : (
          <div className="sent-heat-grid">
            {items.map((sec: SectorSentimentItem) => (
              <SectorTile
                key={sec.industryCode}
                sec={sec}
                active={sec.industryCode === activeCode}
                onSelect={onSelectSector}
                onPrefetch={prefetchSector}
              />
            ))}
          </div>
        )}
      </section>

      {summary ? (
        <section className="sent-card" data-testid="sentiment-sector-detail">
          <header className="sent-card__head">
            <div>
              <h3 className="sent-module__title">
                {summary.industryName} · 板块情绪连续跟踪
                <span className={`sent-tone-badge sent-tone-badge--${toneOfScore(summary.score)}`}>
                  {summary.regimeTag}
                </span>
              </h3>
              <p className="sent-module__question">
                点击下方任意情绪维度卡片，直接在折线图中持续跟踪该板块情绪变化。
              </p>
            </div>
            <span className="sent-card__meta num">
              成分 {summary.memberCount} 只 · 中位 PE {fmtNum(summary.peTtmMedian, 1, "x")}
            </span>
          </header>

          <div className="sent-drawer__kpis num">
            {(
              [
                ["score", fmtNum(summary.score, 1, "分"), summary.turningSignal ?? "综合评分"],
                ["amountSharePct", fmtNum(summary.amountSharePct, 2, "%"), `分位 P${fmtNum(summary.amountSharePctile, 1)}`],
                ["advanceRatio", fmtNum(summary.advanceRatio, 1, "%"), `均涨跌 ${fmtSigned(summary.pctChgAvg, 2, "%")}`],
                ["aboveMa20Ratio", fmtNum(summary.aboveMa20Ratio, 1, "%"), "趋势宽度"],
                ["avgTurnoverRate", fmtNum(summary.avgTurnoverRate, 2, "%"), "自由流通换手"],
              ] as Array<[SectorSeriesField, string, string]>
            ).map(([k, val, sub]) => (
              <button
                key={k}
                type="button"
                className={`sent-mini-kpi sent-mini-kpi--btn${field === k ? " sent-mini-kpi--active" : ""}`}
                onClick={() => setField(k)}
              >
                <span className="sent-mini-kpi__label">{FIELD_META[k].label}</span>
                <strong className="sent-mini-kpi__val">{val}</strong>
                <span className="sent-mini-kpi__sub">{sub}</span>
              </button>
            ))}
          </div>

          {detailQuery.isPending && series.length === 0 ? (
            <div className="sent-chart-slot" style={{ minHeight: 280 }}>
              <p className="sent-trend__state num">正在读取板块情绪折线…</p>
            </div>
          ) : series.length > 0 ? (
            <div
              className={`sent-chart-slot${detailQuery.isFetching ? " sent-fetching" : ""}`}
              style={{ minHeight: 280 }}
              data-testid="sentiment-sector-chart"
            >
              <EChart option={chartOption} height={280} />
            </div>
          ) : (
            <p className="sent-trend__state num">该板块暂无连续历史序列。</p>
          )}

          {(detailQuery.data?.topStocks.length ?? 0) > 0 ? (
            <div className="sent-subtable">
              <h4 className="sent-card__title">板块核心活跃标的（点击穿透至个股情绪）</h4>
              <table className="sent-table">
                <thead>
                  <tr>
                    <th>标的</th>
                    <th className="sent-th--num">当日涨跌</th>
                    <th className="sent-th--num">换手率</th>
                    <th className="sent-th--num">量比</th>
                    <th>异动信号</th>
                  </tr>
                </thead>
                <tbody>
                  {detailQuery.data!.topStocks.map((st) => (
                    <tr
                      key={st.symbol}
                      className="sent-row sent-row--clickable"
                      onClick={() => onDrillStock(st.symbol)}
                    >
                      <td className="sent-cell-label">
                        <strong>{st.name}</strong> <span className="sent-tag num">{st.symbol}</span>
                        <span className="sent-track-btn">个股走势 →</span>
                      </td>
                      <td className="sent-cell-value num">{fmtSigned(st.pctChg, 2, "%")}</td>
                      <td className="sent-cell-value num">{fmtNum(st.turnoverRate, 2, "%")}</td>
                      <td className="sent-cell-value num">{fmtNum(st.volumeRatio, 2)}</td>
                      <td className="sent-cell-meta">{st.turningSignal ?? "--"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
