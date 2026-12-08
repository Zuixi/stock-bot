import { Link } from "react-router-dom";
import { Button, Tag, Tooltip } from "antd";
import { BookOutlined, CheckOutlined, EditOutlined, ExportOutlined, EyeInvisibleOutlined, StarFilled } from "@ant-design/icons";
import type { ContentItem, ContentStateStatus } from "@/shared/api/content";
import { ChangeText, NumberText } from "@/shared/ui";
import { FINE_SUBTYPE_LABEL, SOURCE_LABEL, STATE_LABEL, TIER_META, formatNewsTime, primaryStock } from "./newsMeta";
import { ResearchReportDetails } from "./ResearchReportDetails";

const PERIOD_METRICS = [
  { key: "revenue", label: "主营业务收入" },
  { key: "net_profit", label: "归母净利润" },
];

export interface ContentCardProps {
  item: ContentItem;
  selected?: boolean;
  pending?: boolean;
  onSelect: (item: ContentItem) => void;
  onUpdateState: (id: number, status: ContentStateStatus) => void;
}

export function ContentCard({ item, selected, pending, onSelect, onUpdateState }: ContentCardProps) {
  const isReport = item.content_type === "report";
  const tier = TIER_META[item.publisher_tier] ?? { label: item.publisher_tier, tone: "media" as const };
  const subKey = item.fine_subtype || (typeof item.extracted?.subtype === "string" ? item.extracted.subtype : "");
  const subLabel = FINE_SUBTYPE_LABEL[subKey] ?? subKey;
  const stock = primaryStock(item);
  const quote = item.stock_quote;
  const tags = item.event_tags ?? [];
  const isRead = item.user_state === "read" || item.user_state === "ignored" || item.user_state === "archived";

  const periodMetrics = PERIOD_METRICS.flatMap(({ key, label }) => {
    const metric = item.metrics.find((m) => m.metric_key === key);
    return metric ? [{ label, metric }] : [];
  });
  const missingReason =
    typeof item.extracted?.missing_reason === "string" && item.extracted.missing_reason !== ""
      ? item.extracted.missing_reason
      : null;

  const classes = [
    "nw-card",
    selected ? "nw-card--selected" : "",
    isRead ? "nw-card--read" : "",
    item.effective === false ? "nw-card--ineffective" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <li className={classes} data-testid="content-row" onClick={() => onSelect(item)}>
      <div className="nw-card__head">
        <span className={`nw-tier nw-tier--${tier.tone}`}>{tier.label}</span>
        {subLabel && <Tag bordered={false} style={{ marginInlineEnd: 0, fontSize: 11.5 }}>{subLabel}</Tag>}
        {item.impact === "high" && <Tag color="red" bordered={false} style={{ marginInlineEnd: 0, fontSize: 11 }}>重点</Tag>}
        {tags.slice(0, 3).map((t) => (
          <Tag
            key={t}
            bordered={false}
            color={t.includes("问询") || t.includes("减持") || t.includes("预亏") || t.includes("下调") ? "warning" : t.includes("预增") || t.includes("回购") || t.includes("增持") || t.includes("上调") ? "error" : "blue"}
            style={{ marginInlineEnd: 0, fontSize: 11 }}
          >
            {t}
          </Tag>
        ))}
        {item.in_watchlist && (
          <Tag color="gold" bordered={false} icon={<StarFilled />} style={{ marginInlineEnd: 0, fontSize: 11 }}>
            自选
          </Tag>
        )}
        {stock && (
          <Link
            to={`/company/${stock.symbol}`}
            className="nw-stock-chip"
            onClick={(e) => e.stopPropagation()}
          >
            <strong>{stock.name || stock.symbol}</strong>
            <span className="num nw-muted">{stock.symbol}</span>
            {quote?.close != null && <NumberText value={quote.close} />}
            {quote?.pct_chg != null && <ChangeText value={quote.pct_chg} />}
          </Link>
        )}
        <time className="nw-card__time num" dateTime={item.published_at}>
          {formatNewsTime(item.published_at)}
        </time>
      </div>

      <div className="nw-card__title-row">
        <a
          className="nw-card__title"
          data-testid="content-original-link"
          href={item.url}
          target="_blank"
          rel="noreferrer"
          onClick={(e) => e.stopPropagation()}
        >
          {item.title}
        </a>
        <Tooltip title="新窗口打开原文">
          <Button
            type="text"
            size="small"
            icon={<ExportOutlined />}
            aria-label="打开原文"
            href={item.url}
            target="_blank"
            rel="noreferrer"
            onClick={(e) => e.stopPropagation()}
          />
        </Tooltip>
      </div>

      {isReport ? (
        <ResearchReportDetails item={item} />
      ) : (
        <>
          {periodMetrics.length > 0 && (
            <div className="nw-metrics-strip">
              {periodMetrics.map(({ label, metric }) => (
                <div className="nw-metric" key={metric.metric_key}>
                  <span className="nw-metric__label">{label}</span>
                  <span className="nw-muted" style={{ fontSize: 11.5 }}>{metric.period ?? "—"}</span>
                  <span className="nw-metric__val">
                    {metric.value == null ? "—" : <><NumberText value={metric.value} unit="cap" /> 元</>}
                  </span>
                </div>
              ))}
            </div>
          )}
          {!periodMetrics.length && subKey === "periodic" && missingReason && (
            <span className="nw-muted" style={{ fontSize: 11.5 }}>
              核心财务待对齐：{missingReason}
            </span>
          )}
        </>
      )}

      <div className="nw-card__foot">
        <span>
          {item.publisher ?? SOURCE_LABEL[item.source_name] ?? item.source_name}
          {" · "}
          {SOURCE_LABEL[item.source_name] ?? item.source_name}
          {item.user_state && item.user_state !== "new" && (
            <> · <span className="nw-accent">{STATE_LABEL[item.user_state as ContentStateStatus] ?? item.user_state}</span></>
          )}
          {item.user_note && <> · 含批注</>}
        </span>
        <div className="nw-card__actions" onClick={(e) => e.stopPropagation()}>
          <Button
            size="small"
            type={item.user_state === "read" ? "primary" : "default"}
            ghost={item.user_state === "read"}
            icon={<CheckOutlined />}
            loading={pending}
            onClick={() => onUpdateState(item.id, "read")}
          >
            已读
          </Button>
          <Button
            size="small"
            type={item.user_state === "processed" ? "primary" : "default"}
            ghost={item.user_state === "processed"}
            icon={<BookOutlined />}
            loading={pending}
            onClick={() => onUpdateState(item.id, "processed")}
          >
            待深入
          </Button>
          <Button
            size="small"
            icon={<EyeInvisibleOutlined />}
            loading={pending}
            onClick={() => onUpdateState(item.id, "ignored")}
          >
            忽略
          </Button>
          {stock && (
            <Link to={`/me?tab=journal&symbol=${encodeURIComponent(stock.symbol)}&from=news`}>
              <Button size="small" type="text" icon={<EditOutlined />}>记一笔</Button>
            </Link>
          )}
        </div>
      </div>
    </li>
  );
}
