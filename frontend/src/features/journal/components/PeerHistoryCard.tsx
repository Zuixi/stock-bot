import { Typography } from "antd";
import type { JournalEntry, JournalPeerHistory, JournalPeerHistorySelf } from "@/shared/api/journal";
import { verdictLabel } from "@/features/journal/verdicts";

const { Text } = Typography;

const SENTIMENT_TEXT: Record<string, string> = {
  lt_20: "20 分位以下", "20_40": "20–40 分位", "40_60": "40–60 分位", "60_80": "60–80 分位", ge_80: "80 分位以上",
};
const SECTOR_TEXT: Record<string, string> = { "below_-2": "板块 ≤−2%", mid: "板块 −2%~2%", above_2: "板块 ≥2%" };
const MA20_TEXT: Record<string, string> = { neg_5: "距 MA20 <−5%", mid: "距 MA20 −5%~5%", pos_5: "距 MA20 >5%" };

const pct = (v: number | null | undefined, digits = 2, signed = true) =>
  typeof v === "number" && Number.isFinite(v) ? `${signed && v > 0 ? "+" : ""}${v.toFixed(digits)}%` : null;

function bucketText(entry: JournalEntry, history: JournalPeerHistory): string[] {
  const snap = entry.snapshot ?? null;
  const b = history.bucket;
  const sent = pct(snap?.sentiment_percentile, 0, false);
  const sec = pct(snap?.sector_flow_state?.pct);
  const ma = pct(snap?.ma20_dist_pct);
  return [
    sent !== null ? `情绪 ${sent} 分位` : (b && SENTIMENT_TEXT[b.sentiment]) || "情绪 未知",
    sec !== null ? `板块 ${sec}` : (b && SECTOR_TEXT[b.sector]) || "板块 未知",
    ma !== null ? `距 MA20 ${ma}` : (b && MA20_TEXT[b.ma20]) || "距 MA20 未知",
  ];
}

function selfLine(group: JournalPeerHistorySelf | null | undefined, minSample: number): string {
  if (!group) return "你自己：暂时算不出（同类历史缺失）";
  const n = group.n ?? 0;
  if (n === 0) return "你自己：还没有同类复盘记录";
  if (n < minSample || group.insufficient) return `你自己：同类情形下你只有 ${n} 条，样本不足（<${minSample}）`;
  const wrong = group.wrong ?? 0;
  const parts = Object.entries(group.wrong_by ?? {}).filter(([, c]) => c > 0).map(([v, c]) => `${verdictLabel(v)}×${c}`);
  const wrongText = wrong > 0 && parts.length ? `，错的 ${wrong} 次是 ${parts.join("、")}` : "";
  const special = [
    (group.right_for_wrong_reason ?? 0) > 0 && "结果对但理由不成立",
    (group.luck ?? 0) > 0 && "运气成分",
  ].filter(Boolean);
  return `你自己：${n} 条 → ${group.right ?? 0} 对 / ${wrong} 错${wrongText}${special.length ? `（另有 ${special.join("、")}）` : ""}`;
}

function marketLine(history: JournalPeerHistory): string {
  const m = history.market;
  if (!m) return "全市场同桶：暂无可用统计";
  const min = m.min_sample ?? 30;
  if (m.insufficient || (m.n ?? 0) < min) return `全市场同桶（截至 ${m.as_of}）：样本不足（${m.n ?? 0} 条 < ${min}）`;
  const parts = [pct(m.t5_excess_med) && `5 日超额中位 ${pct(m.t5_excess_med)}`, pct(m.t20_excess_med) && `20 日超额中位 ${pct(m.t20_excess_med)}`].filter(Boolean);
  return `全市场同桶（截至 ${m.as_of}，${m.n} 条）：${parts.join("，") || "暂无中位"}`;
}

export interface PeerHistoryCardProps {
  entry: JournalEntry;
}

export function PeerHistoryCard({ entry }: PeerHistoryCardProps) {
  const history = entry.peer_history;
  if (!history) return null;
  const sameSymbol = history.self?.same_symbol ?? null;
  const picked = sameSymbol && (sameSymbol.n ?? 0) > 0 ? sameSymbol : (history.self?.same_bucket ?? null);
  const dims = history.bucket ? bucketText(entry, history) : [];

  return (
    <div className="journal-peer" data-testid="journal-peer-history">
      <Text className="journal-peer__lead" data-testid="journal-peer-bucket">
        {dims.length ? `同类情形（${dims.join(" · ")}）` : "同类情形"}
      </Text>
      <Text className="journal-peer__line" data-testid="journal-peer-self">
        {selfLine(picked, history.self?.min_sample ?? 5)}
      </Text>
      <Text className="journal-peer__line" data-testid="journal-peer-market">{marketLine(history)}</Text>
      {history.notes.length > 0 && (
        <Text className="journal-peer__note" data-testid="journal-peer-note">{history.notes.join("；")}</Text>
      )}
    </div>
  );
}
