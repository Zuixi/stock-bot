import { Card } from "antd";
import { useNavigate } from "react-router-dom";
import { EChart, sparkOption } from "@/shared/ui/EChart";
import { useElementWidth } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import type { GlobalIndexCard } from "@/shared/api/marketData";
import "./marketCommon.css";

const MARKET_BADGE: Record<string, string> = {
  CN: "#ef4444", HK: "#f59e0b", JP: "#1677ff", KR: "#6366f1", US: "#0ea5e9",
};

const sparkPointsForWidth = (w: number) => (w <= 0 ? 0 : Math.max(8, Math.min(60, Math.round(w / 3))));

export function GlobalIndexCardView({ index }: { index: GlobalIndexCard }) {
  const navigate = useNavigate();
  const { colors } = useTheme();
  const badgeColor = MARKET_BADGE[index.market] ?? colors.flat;
  const { ref: sparkRef, width: sparkWidth } = useElementWidth<HTMLDivElement>();
  const color = index.pctChange != null && index.pctChange > 0 ? colors.up
    : index.pctChange != null && index.pctChange < 0 ? colors.down : colors.flat;
  const sparkColor = index.spark.length > 1
    ? (index.spark[index.spark.length - 1] - index.spark[0] >= 0 ? colors.up : colors.down) : colors.flat;
  const pts = sparkPointsForWidth(sparkWidth);

  return (
    <Card hoverable size="small" onClick={() => navigate(`/index/${index.tsCode}`)} styles={{ body: { padding: "12px 16px" } }}>
      <div className="global-index-card__row">
        <div className="global-index-card__name-col">
          <div className="global-index-card__name-row">
            <span style={{
              display: "inline-flex", alignItems: "center", justifyContent: "center",
              width: 22, height: 22, borderRadius: "50%", fontSize: 10, fontWeight: 600,
              color: "#fff", backgroundColor: badgeColor, flexShrink: 0,
            }}>{index.market}</span>
            <span className="global-index-card__name" style={{ color: colors.textPrimary }}>{index.name}</span>
            <span className="global-index-card__code">{index.market} {index.tsCode.split(".")[0]}</span>
          </div>
        </div>
        <div className="global-index-card__num-col">
          <div className="global-index-card__price num" style={{ color: colors.textPrimary }}>
            {index.price == null ? "—" : index.price.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
          </div>
          <div className="global-index-card__change num" style={{ color, backgroundColor: `${color}1f` }}>
            {index.pctChange == null ? "—" : `${index.pctChange > 0 ? "+" : ""}${index.pctChange.toFixed(2)}%`}
            {index.change != null ? <span style={{ fontWeight: 400, marginLeft: 4 }}>{index.change > 0 ? "+" : ""}{index.change.toFixed(2)}</span> : null}
          </div>
          {index.spark.length > 2 ? (
            <div className="global-index-card__spark" ref={sparkRef} data-spark-points={pts || index.spark.length} data-spark-total={index.spark.length}>
              <EChart option={sparkOption(index.spark, sparkColor, pts || undefined)} height={30} silent />
            </div>
          ) : null}
        </div>
      </div>
    </Card>
  );
}
