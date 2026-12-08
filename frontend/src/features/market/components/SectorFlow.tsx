import { Skeleton } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchCapitalFlow, fetchSectors, fetchSwPerformance } from "@/shared/api/market";
import { DataRow, freshnessBadges } from "@/shared/ui";
import { BreadthBar } from "./BreadthBar";
import { fmtAmountParts, formatCnDate } from "./format";
import { useMarketPolling } from "../hooks/useMarketPolling";
import "./marketCommon.css";

const STALE_TIME = 60_000;
const ROWS = 8;

export function SectorFlow() {
  const { refetchInterval } = useMarketPolling();
  const swQuery = useQuery({ queryKey: ["market", "sw-performance"], queryFn: fetchSwPerformance, staleTime: STALE_TIME, refetchInterval, retry: 0 });
  const usingCsrc = swQuery.isError;
  const sectorsQuery = useQuery({ queryKey: ["market", "sectors"], queryFn: () => fetchSectors(), staleTime: STALE_TIME, refetchInterval, enabled: usingCsrc });
  const flowQuery = useQuery({ queryKey: ["market", "capital-flow"], queryFn: fetchCapitalFlow, staleTime: STALE_TIME, refetchInterval });

  const swRows = (swQuery.data?.items ?? []).slice(0, ROWS);
  const csrcRows = [...(sectorsQuery.data?.items ?? [])].sort((a, b) => b.changePercent - a.changePercent).slice(0, ROWS);
  const flows = (flowQuery.data?.items ?? []).slice(0, ROWS);
  const maxAbs = Math.max(1, ...flows.flatMap((f) => [Math.abs(f.inflow), Math.abs(f.outflow)]));

  const leftLoading = usingCsrc ? sectorsQuery.isLoading : swQuery.isLoading;
  const leftError = usingCsrc ? sectorsQuery.isError : swQuery.isError;
  const hasLeft = usingCsrc ? csrcRows.length > 0 : swRows.length > 0;
  const asOf = usingCsrc ? sectorsQuery.data?.asOf : swQuery.data?.asOf;
  const quality = usingCsrc ? sectorsQuery.data?.asOfQuality : swQuery.data?.asOfQuality;

  return (
    <div className="sector-flow">
      <div className="sector-flow__basis">
        {`行业口径：${usingCsrc ? "证监会" : "申万一级"}`}
        {asOf ? ` · 数据截至 ${formatCnDate(asOf)}` : ""}
        {freshnessBadges({ asOf, quality }).map((text) => <span className="section-card__quality" key={text}>{text}</span>)}
      </div>
      <div className="sector-flow__cols">
        <div className="sector-flow__col">
          <div className="sector-flow__sub">行业涨跌</div>
          {leftLoading ? (
            <Skeleton active paragraph={{ rows: 4 }} title={false} />
          ) : leftError ? (
            <div className="sector-flow__empty">行业涨跌暂不可用，请稍后重试</div>
          ) : !hasLeft ? (
            <div className="sector-flow__empty">暂无行业涨跌数据</div>
          ) : usingCsrc ? (
            csrcRows.map((s) => <DataRow key={s.name} title={s.name} delta={s.changePercent} />)
          ) : (
            swRows.map((s) => {
              const amount = fmtAmountParts(s.total_amount);
              return (
                <div className="sector-flow__industry" key={s.code}>
                  <DataRow title={s.name} ticker={`当日有行情 ${s.member_count}只`} value={amount.value} unit={amount.unit} valuePlaceholder="--" delta={s.avg_pct_chg} />
                  <BreadthBar up={s.up_count} down={s.down_count} label={`${s.name} 涨${s.up_count} · 跌${s.down_count}`} />
                </div>
              );
            })
          )}
        </div>
        <div className="sector-flow__col">
          <div className="sector-flow__sub">
            板块资金流<span className="sector-flow__note">近似口径：涨/跌股成交额估算，非主力净流入</span>
          </div>
          {flowQuery.isLoading ? (
            <Skeleton active paragraph={{ rows: 4 }} title={false} />
          ) : flows.length > 0 ? (
            flows.map((f) => {
              const net = f.inflow + f.outflow;
              const label = net > 0 ? "净流入" : net < 0 ? "净流出" : "净额";
              const tone = net > 0 ? "is-up" : net < 0 ? "is-down" : "is-flat";
              return (
                <div className="sector-flow__flow" key={f.name}>
                  <span className="sector-flow__flow-name" title={f.name}>{f.name}</span>
                  <span className="sector-flow__flow-bar" aria-hidden>
                    <span className="sector-flow__flow-in" style={{ width: `${(Math.abs(f.inflow) / maxAbs) * 50}%` }} />
                    <span className="sector-flow__flow-out" style={{ width: `${(Math.abs(f.outflow) / maxAbs) * 50}%` }} />
                  </span>
                  <span className={`sector-flow__flow-net ${tone} num`}>
                    {label} {net > 0 ? "+" : net < 0 ? "−" : ""}{Math.abs(net).toFixed(2)}亿
                  </span>
                </div>
              );
            })
          ) : (
            <div className="sector-flow__empty">{flowQuery.isError ? "资金流暂不可用，请稍后重试" : "暂无板块资金流数据"}</div>
          )}
        </div>
      </div>
    </div>
  );
}
