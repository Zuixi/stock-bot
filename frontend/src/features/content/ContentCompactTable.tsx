import { Link } from "react-router-dom";
import { Button, Space, Table, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { ExportOutlined, StarFilled } from "@ant-design/icons";
import type { ContentItem } from "@/shared/api/content";
import { ChangeText, NumberText } from "@/shared/ui";
import { FINE_SUBTYPE_LABEL, formatNewsTime, primaryStock, resolveRatingChange } from "./newsMeta";

export interface ContentCompactTableProps {
  items: ContentItem[];
  mode: "report" | "announcement" | "mixed";
  selectedId?: number;
  onSelect: (item: ContentItem) => void;
}

export function ContentCompactTable({ items, mode, selectedId, onSelect }: ContentCompactTableProps) {
  const isReport = mode === "report";
  const columns: ColumnsType<ContentItem> = [
    {
      title: "标的",
      key: "stock",
      width: 155,
      render: (_, item) => {
        const s = primaryStock(item);
        if (!s) return <span className="nw-muted">—</span>;
        return (
          <Space direction="vertical" size={0}>
            <Space size={4}>
              {item.in_watchlist && <StarFilled style={{ color: "var(--sent-extreme-hot)", fontSize: 11 }} />}
              <Link to={`/company/${s.symbol}`} onClick={(e) => e.stopPropagation()} style={{ fontWeight: 600 }}>
                {s.name || s.symbol}
              </Link>
            </Space>
            <span className="num nw-muted" style={{ fontSize: 11.5 }}>
              {s.symbol} {item.stock_quote?.pct_chg != null && <ChangeText value={item.stock_quote.pct_chg} />}
            </span>
          </Space>
        );
      },
    },
    {
      title: isReport ? "研报标题" : "标题",
      key: "title",
      render: (_, item) => (
        <Space direction="vertical" size={2}>
          <a
            href={item.url}
            target="_blank"
            rel="noreferrer"
            data-testid="content-original-link"
            onClick={(e) => e.stopPropagation()}
            style={{ color: "var(--text-primary)", fontWeight: 500 }}
          >
            {item.title}
          </a>
          <Space size={4} wrap>
            <span className="nw-muted" style={{ fontSize: 11.5 }}>{item.publisher ?? item.source_name}</span>
            {item.fine_subtype && (
              <Tag bordered={false} style={{ marginInlineEnd: 0, fontSize: 11 }}>
                {FINE_SUBTYPE_LABEL[item.fine_subtype] ?? item.fine_subtype}
              </Tag>
            )}
          </Space>
        </Space>
      ),
    },
    ...(isReport
      ? ([
          {
            title: "评级 / 变动",
            key: "rating",
            width: 120,
            render: (_, item) => {
              const r = item.metrics.find((m) => m.metric_key === "rating")?.value_text;
              const rc = resolveRatingChange(item);
              return (
                <Space size={4}>
                  <span>{r || "—"}</span>
                  {rc && (
                    <Tag
                      bordered={false}
                      color={rc.tone === "up" ? "error" : rc.tone === "down" ? "success" : rc.tone === "accent" ? "blue" : "default"}
                      style={{ marginInlineEnd: 0, fontSize: 11 }}
                    >
                      {rc.text}
                    </Tag>
                  )}
                </Space>
              );
            },
          },
          {
            title: "目标价 / 空间",
            key: "target",
            width: 130,
            align: "right",
            render: (_, item) => {
              const tp = item.metrics.find((m) => m.metric_key === "target_price")?.value;
              if (tp == null) return <span className="nw-muted">—</span>;
              return (
                <Space direction="vertical" size={0} align="end">
                  <NumberText value={tp} />
                  {item.target_upside_pct != null && <ChangeText value={item.target_upside_pct} />}
                </Space>
              );
            },
          },
        ] as ColumnsType<ContentItem>)
      : ([
          {
            title: "核心指标 / 标签",
            key: "core",
            width: 200,
            render: (_, item) => {
              const rev = item.metrics.find((m) => m.metric_key === "revenue");
              const np = item.metrics.find((m) => m.metric_key === "net_profit");
              if (rev || np) {
                return (
                  <Space direction="vertical" size={0} style={{ fontSize: 12 }}>
                    {rev?.value != null && <span>营收 <NumberText value={rev.value} unit="cap" /></span>}
                    {np?.value != null && <span>净利 <NumberText value={np.value} unit="cap" /></span>}
                  </Space>
                );
              }
              return (
                <Space size={4} wrap>
                  {(item.event_tags ?? []).slice(0, 2).map((t) => (
                    <Tag key={t} bordered={false} style={{ marginInlineEnd: 0, fontSize: 11 }}>{t}</Tag>
                  ))}
                </Space>
              );
            },
          },
        ] as ColumnsType<ContentItem>)),
    {
      title: "披露时间",
      key: "published_at",
      width: 132,
      align: "right",
      render: (_, item) => <span className="num nw-muted" style={{ fontSize: 11.5 }}>{formatNewsTime(item.published_at)}</span>,
    },
    {
      title: "原文",
      key: "open",
      width: 56,
      align: "center",
      render: (_, item) => (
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
      ),
    },
  ];

  return (
    <div className="nw-board-table">
      <Table<ContentItem>
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={items}
        pagination={false}
        scroll={{ x: 760 }}
        onRow={(record) => ({
          onClick: () => onSelect(record),
          style: {
            cursor: "pointer",
            background: record.id === selectedId ? "var(--hover)" : undefined,
          },
          "data-testid": "content-row",
        })}
      />
    </div>
  );
}
