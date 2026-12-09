import { useMemo, useState, type FormEvent } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { EChart } from "@/shared/ui/EChart";
import { formatCnDate } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import { fetchStockSentimentDetail } from "../api";
import { fmtNum, fmtSigned } from "../metricFormat";

type StockChartMode = "score_close" | "turnoverRate" | "volumeRatio";

const MODE_LABELS: Record<StockChartMode, string> = {
  score_close: "个股情绪 × 收盘价",
  turnoverRate: "自由流通换手率 (%)",
  volumeRatio: "量比轨迹",
};

const QUICK_SYMBOLS = [
  { symbol: "600519", label: "贵州茅台" },
  { symbol: "300750", label: "宁德时代" },
  { symbol: "002594", label: "比亚迪" },
  { symbol: "601318", label: "中国平安" },
];

export interface StockSentimentWorkspaceProps {
  symbol: string;
  onSelectSymbol: (sym: string) => void;
  onJumpSector: (industryCode: string) => void;
  onJumpMarket: () => void;
}

export function StockSentimentWorkspace({
  symbol,
  onSelectSymbol,
  onJumpSector,
  onJumpMarket,
}: StockSentimentWorkspaceProps) {
  const { colors } = useTheme();
  const [input, setInput] = useState(symbol);
  const [mode, setMode] = useState<StockChartMode>("score_close");

  const activeSym = symbol || QUICK_SYMBOLS[0].symbol;

  const stockQuery = useQuery({
    queryKey: ["sentiment", "stock-detail", activeSym],
    queryFn: () => fetchStockSentimentDetail(activeSym, 120),
    enabled: Boolean(activeSym),
    placeholderData: keepPreviousData,
    staleTime: 10 * 60_000,
    retry: 0,
  });

  const data = stockQuery.data;
  const series = data?.series ?? [];

  const option = useMemo(() => {
    const periods = series.map((p) => p.tradeDate);
    if (mode === "score_close") {
      return {
        animation: false,
        legend: { top: 0, right: 8, textStyle: { fontSize: 11 } },
        grid: { left: 44, right: 52, top: 32, bottom: 52 },
        tooltip: {
          trigger: "axis",
          formatter: (params: unknown) => {
            const list = params as Array<{ dataIndex: number }>;
            const pt = list?.[0] != null ? series[list[0].dataIndex] : undefined;
            if (!pt) return "";
            return `<b>${formatCnDate(pt.tradeDate)}</b><br/>个股情绪：${fmtNum(pt.score, 1)} 分<br/>收盘价：${fmtNum(pt.close, 2)}（${fmtSigned(pt.pctChg, 2, "%")}）`;
          },
        },
        xAxis: {
          type: "category",
          data: periods,
          boundaryGap: false,
          axisLabel: { formatter: (v: string) => v.slice(5), hideOverlap: true },
        },
        yAxis: [
          { type: "value", min: 0, max: 100 },
          { type: "value", scale: true, splitLine: { show: false } },
        ],
        dataZoom: [
          { type: "inside", start: 0, end: 100 },
          { type: "slider", height: 16, bottom: 8 },
        ],
        series: [
          {
            name: "个股情绪分",
            type: "line",
            yAxisIndex: 0,
            data: series.map((p) => p.score),
            connectNulls: false,
            showSymbol: false,
            lineStyle: { width: 2, color: colors.accent },
            itemStyle: { color: colors.accent },
          },
          {
            name: "收盘价",
            type: "line",
            yAxisIndex: 1,
            data: series.map((p) => p.close),
            connectNulls: false,
            showSymbol: false,
            lineStyle: { width: 1.4, type: "dashed", color: colors.textSecondary },
            itemStyle: { color: colors.textSecondary },
          },
        ],
      };
    }

    const fieldLabel = MODE_LABELS[mode];
    return {
      animation: false,
      grid: { left: 44, right: 52, top: 32, bottom: 52 },
      tooltip: {
        trigger: "axis",
        formatter: (params: unknown) => {
          const list = params as Array<{ dataIndex: number }>;
          const pt = list?.[0] != null ? series[list[0].dataIndex] : undefined;
          if (!pt) return "";
          return `<b>${formatCnDate(pt.tradeDate)}</b><br/>${fieldLabel}：${fmtNum(pt[mode], 2)}`;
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
          data: series.map((p) => p[mode]),
          connectNulls: false,
          showSymbol: false,
          lineStyle: { width: 2, color: colors.accent },
          itemStyle: { color: colors.accent },
        },
      ],
    };
  }, [series, mode, colors]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = input.trim().toUpperCase();
    if (cleaned) onSelectSymbol(cleaned);
  };

  return (
    <div className="sent-scope-view" data-testid="sentiment-stock-workspace">
      <section className="sent-card">
        <form className="sent-stock-search" onSubmit={handleSubmit}>
          <label htmlFor="sent-stock-input" className="sent-stock-search__label">
            个股代码：
          </label>
          <input
            id="sent-stock-input"
            className="sent-stock-search__input num"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="例如 600519 或 300750"
          />
          <button type="submit" className="sent-seg__btn sent-seg__btn--active">
            跟踪情绪
          </button>
          <div className="sent-stock-quick">
            {QUICK_SYMBOLS.map((q) => (
              <button
                key={q.symbol}
                type="button"
                className={`sent-seg__btn${activeSym === q.symbol ? " sent-seg__btn--active" : ""}`}
                onClick={() => {
                  setInput(q.symbol);
                  onSelectSymbol(q.symbol);
                }}
              >
                {q.label}
              </button>
            ))}
          </div>
        </form>
      </section>

      {stockQuery.isPending && !data ? (
        <div className="sent-chart-slot" style={{ minHeight: 360 }}>
          <p className="sent-trend__state num">正在读取 {activeSym} 情绪轨迹…</p>
        </div>
      ) : stockQuery.isError && !data ? (
        <p className="sent-trend__state num">
          未找到 {activeSym} 的行情与情绪记录（请确认 6 位 A 股代码已入库）。
        </p>
      ) : !data ? null : (
        <>
          <section className="sent-triple" data-testid="sentiment-triple-alignment">
            <button type="button" className="sent-triple__node" onClick={onJumpMarket}>
              <span className="sent-triple__cap">全市场（定仓位）</span>
              <strong className="num">{fmtNum(data.triple.marketScore, 1, "分")}</strong>
            </button>
            <span className="sent-triple__arrow">→</span>
            <button
              type="button"
              className="sent-triple__node"
              disabled={!data.triple.sectorCode}
              onClick={() => data.triple.sectorCode && onJumpSector(data.triple.sectorCode)}
            >
              <span className="sent-triple__cap">
                {data.triple.sectorName ? `申万·${data.triple.sectorName}` : "所属行业"}
              </span>
              <strong className="num">{fmtNum(data.triple.sectorScore, 1, "分")}</strong>
            </button>
            <span className="sent-triple__arrow">→</span>
            <div className="sent-triple__node sent-triple__node--active">
              <span className="sent-triple__cap">当前个股 · {data.name}</span>
              <strong className="num">{fmtNum(data.triple.stockScore, 1, "分")}</strong>
            </div>
            <div className="sent-triple__summary">
              <span>{data.triple.summary}</span>
              <Link className="sent-drawer__link" to={`/company/${data.symbol}`}>
                打开个股详情 →
              </Link>
            </div>
          </section>

          <section className="sent-card" data-testid="sentiment-stock-detail">
            <header className="sent-card__head">
              <div>
                <h3 className="sent-module__title">
                  {data.name} ({data.symbol}) · 个股情绪连续跟踪
                  <span className="sent-tag">{data.regimeTag}</span>
                </h3>
                {data.turningSignal ? (
                  <p className="sent-module__note">形态提示：{data.turningSignal}</p>
                ) : null}
              </div>
              <div className="sent-seg" role="group" aria-label="个股折线指标">
                {(Object.keys(MODE_LABELS) as StockChartMode[]).map((m) => (
                  <button
                    key={m}
                    type="button"
                    className={`sent-seg__btn${mode === m ? " sent-seg__btn--active" : ""}`}
                    onClick={() => setMode(m)}
                  >
                    {MODE_LABELS[m]}
                  </button>
                ))}
              </div>
            </header>

            <div className="sent-drawer__kpis num">
              <div className="sent-mini-kpi">
                <span className="sent-mini-kpi__label">个股情绪分</span>
                <strong className="sent-mini-kpi__val">{fmtNum(data.score, 1, "分")}</strong>
                <span className="sent-mini-kpi__sub">
                  相对板块 {fmtSigned(data.triple.vsSectorSpread, 1, "pt")}
                </span>
              </div>
              <div className="sent-mini-kpi">
                <span className="sent-mini-kpi__label">自由流通换手</span>
                <strong className="sent-mini-kpi__val">{fmtNum(data.turnoverRate, 2, "%")}</strong>
                <span className="sent-mini-kpi__sub">
                  分位 P{fmtNum(data.turnoverPctile, 1)}
                </span>
              </div>
              <div className="sent-mini-kpi">
                <span className="sent-mini-kpi__label">量比 / 20日涨跌</span>
                <strong className="sent-mini-kpi__val">{fmtNum(data.volumeRatio, 2)}</strong>
                <span className="sent-mini-kpi__sub">20D {fmtSigned(data.pctChg20d, 2, "%")}</span>
              </div>
              <div className="sent-mini-kpi">
                <span className="sent-mini-kpi__label">PE(TTM) 估值锚</span>
                <strong className="sent-mini-kpi__val">{fmtNum(data.peTtm, 1, "x")}</strong>
                <span className="sent-mini-kpi__sub">分位 P{fmtNum(data.pePctile, 1)}</span>
              </div>
            </div>

            {series.length > 0 ? (
              <div
                className={`sent-chart-slot${stockQuery.isFetching ? " sent-fetching" : ""}`}
                style={{ minHeight: 300 }}
                data-testid="sentiment-stock-chart"
              >
                <EChart option={option} height={300} />
              </div>
            ) : (
              <p className="sent-trend__state num">暂无个股情绪历史点。</p>
            )}
          </section>
        </>
      )}
    </div>
  );
}
