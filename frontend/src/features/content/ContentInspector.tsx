import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Drawer, Input, Segmented, Space, Spin, Tag, message } from "antd";
import { EditOutlined, ExportOutlined, SaveOutlined, StarFilled } from "@ant-design/icons";
import {
  fetchContentContext,
  updateContentState,
  type ContentItem,
  type ContentStateStatus,
} from "@/shared/api/content";
import { ChangeText, NumberText } from "@/shared/ui";
import { FINE_SUBTYPE_LABEL, SOURCE_LABEL, TIER_META, formatNewsTime, formatShortDate } from "./newsMeta";

const TIMELINE_KIND_LABEL: Record<string, { text: string; color: string }> = {
  announcement: { text: "公告", color: "blue" },
  report: { text: "研报", color: "purple" },
  policy: { text: "政策", color: "red" },
  news: { text: "快讯", color: "cyan" },
  dragon_tiger: { text: "龙虎榜", color: "volcano" },
  block_trade: { text: "大宗", color: "gold" },
};

export interface ContentInspectorProps {
  item: ContentItem | null;
  drawerMode?: boolean;
  drawerOpen?: boolean;
  onCloseDrawer?: () => void;
  onSelectContentId?: (id: number) => void;
}

function InspectorBody({
  item,
  onSelectContentId,
}: {
  item: ContentItem | null;
  onSelectContentId?: (id: number) => void;
}) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<ContentStateStatus>("read");
  const [note, setNote] = useState("");

  const ctxQuery = useQuery({
    queryKey: ["content-context", item?.id],
    queryFn: () => fetchContentContext(item!.id),
    enabled: item != null,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });

  const detail = item && ctxQuery.data?.item?.id === item.id ? ctxQuery.data.item : item;

  useEffect(() => {
    if (!detail) return;
    const st = detail.user_state;
    setStatus(
      st === "processed" || st === "archived" || st === "ignored" || st === "read" ? st : "read"
    );
    setNote(detail.user_note ?? "");
  }, [detail?.id, detail?.user_state, detail?.user_note]);

  const saveMutation = useMutation({
    mutationFn: () => updateContentState(detail!.id, status, note.trim() || null),
    onSuccess: () => {
      message.success("状态与批注已保存");
      void queryClient.invalidateQueries({ queryKey: ["content-feed"] });
      void queryClient.invalidateQueries({ queryKey: ["content-brief"] });
      void queryClient.invalidateQueries({ queryKey: ["content-nav-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["content-context", detail?.id] });
    },
    onError: (err: Error) => message.error(err.message || "保存失败"),
  });

  if (!detail) {
    return (
      <div className="nw-muted" style={{ padding: "24px 8px", textAlign: "center", fontSize: 13 }}>
        点击左侧任一条资讯，即可查看抽取验原（source_span）、关联标的近 30 日事件链与投研笔记。
      </div>
    );
  }

  const tier = TIER_META[detail.publisher_tier] ?? { label: detail.publisher_tier, tone: "media" as const };
  const snap = ctxQuery.data?.stock_snapshot ?? detail.stock_quote;
  const spans = ctxQuery.data?.source_spans ?? [];
  const timeline = ctxQuery.data?.related_timeline ?? [];
  const peer = ctxQuery.data?.peer_reports;

  return (
    <>
      <div className="nw-inspector__sec">
        <div className="nw-inspector__label">
          <span>验原与基础信息</span>
          <a href={detail.url} target="_blank" rel="noreferrer" style={{ color: "var(--accent)", textDecoration: "none", fontWeight: 600 }}>
            打开原文 <ExportOutlined />
          </a>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
          <span className={`nw-tier nw-tier--${tier.tone}`}>{tier.label}</span>
          {detail.fine_subtype && (
            <Tag bordered={false} style={{ marginInlineEnd: 0 }}>
              {FINE_SUBTYPE_LABEL[detail.fine_subtype] ?? detail.fine_subtype}
            </Tag>
          )}
          {detail.in_watchlist && (
            <Tag color="gold" bordered={false} icon={<StarFilled />} style={{ marginInlineEnd: 0 }}>自选</Tag>
          )}
        </div>
        <div style={{ fontSize: 14.5, fontWeight: 700, lineHeight: 1.48, color: "var(--text-primary)" }}>
          {detail.title}
        </div>
        <div className="nw-muted num" style={{ fontSize: 11.5, display: "flex", flexWrap: "wrap", gap: "4px 12px" }}>
          <span>主体：{detail.publisher ?? SOURCE_LABEL[detail.source_name] ?? detail.source_name}</span>
          <span>发布：{formatNewsTime(detail.published_at)}</span>
          <span>入库：{formatNewsTime(detail.ingested_at)}</span>
        </div>
      </div>

      {snap && (
        <div className="nw-inspector__sec">
          <div className="nw-inspector__label">
            <span>关联标的速览</span>
            <Link to={`/company/${snap.symbol}`} style={{ color: "var(--accent)", textDecoration: "none" }}>
              公司分析 ›
            </Link>
          </div>
          <div className="nw-stock-box">
            <div>
              <div style={{ fontWeight: 700, fontSize: 14 }}>
                {snap.name || snap.symbol} <span className="num nw-muted" style={{ fontWeight: 400, fontSize: 12 }}>{snap.symbol}</span>
              </div>
              <div className="nw-muted" style={{ fontSize: 11.5 }}>
                {snap.industry || "行业未标注"}{snap.trade_date ? ` · 截至 ${snap.trade_date}` : ""}
              </div>
            </div>
            <div style={{ textAlign: "right" }}>
              <div className="num" style={{ fontWeight: 700, fontSize: 15 }}>
                {snap.close != null ? <NumberText value={snap.close} /> : "—"}
              </div>
              <div style={{ fontSize: 12 }}>
                {snap.pct_chg != null ? <ChangeText value={snap.pct_chg} /> : <span className="nw-muted">—</span>}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="nw-inspector__sec">
        <div className="nw-inspector__label">
          <span>抽取验原 · SOURCE SPAN</span>
          <span className="nw-muted" style={{ fontWeight: 400 }}>
            模式：{detail.extraction_meta?.mode ?? "rule"}
          </span>
        </div>
        {ctxQuery.isLoading && !ctxQuery.data ? (
          <Spin size="small" />
        ) : spans.length > 0 ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {spans.slice(0, 5).map((sp, idx) => (
              <div className="nw-inspector__quote" key={`${String(sp.metric_key)}-${idx}`}>
                <div style={{ fontWeight: 600, fontSize: 11.5, marginBottom: 2 }}>
                  {String(sp.metric_key)}
                  {sp.period ? ` (${String(sp.period)})` : ""}
                  {sp.table ? ` · ${String(sp.table)}` : ""}
                  {sp.ann_date ? ` · ${String(sp.ann_date)}` : ""}
                </div>
                <div className="num nw-muted" style={{ fontSize: 11.5 }}>
                  {typeof sp.quote === "string" && sp.quote ? sp.quote : `value=${String(sp.value ?? sp.value_text ?? "—")}`}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="nw-inspector__slot-hint">
            当前条目为原文直链模式（不落正文/PDF），可点击上方「打开原文」直达交易所或机构原件。
          </div>
        )}
        <div className="nw-inspector__slot-hint">
          AI 深度摘要 / 观点抽取模块已预留标准接口（当前关闭，全量展示确定性结构化与规则字段）。
        </div>
      </div>

      {peer && peer.report_count > 0 && (
        <div className="nw-inspector__sec">
          <div className="nw-inspector__label">
            <span>近 {peer.window_days} 日卖方研报汇总</span>
            <span className="num">{peer.report_count} 份</span>
          </div>
          <div className="nw-metrics-strip">
            <div className="nw-metric">
              <span className="nw-metric__label">评级分布</span>
              <span className="nw-metric__val">
                {Object.entries(peer.ratings).map(([k, v]) => `${k}×${v}`).join(" / ") || "—"}
              </span>
            </div>
            {peer.avg_target_price != null && (
              <div className="nw-metric">
                <span className="nw-metric__label">目标价均值</span>
                <span className="nw-metric__val">
                  <NumberText value={peer.avg_target_price} /> 元
                  {peer.min_target_price != null && peer.max_target_price != null && peer.min_target_price !== peer.max_target_price && (
                    <span className="nw-muted" style={{ fontWeight: 400, marginLeft: 4 }}>
                      (<NumberText value={peer.min_target_price} />~<NumberText value={peer.max_target_price} />)
                    </span>
                  )}
                </span>
              </div>
            )}
          </div>
        </div>
      )}

      {snap && (
        <div className="nw-inspector__sec">
          <div className="nw-inspector__label">
            <span>近 30 日跨流事件链</span>
            <span className="num">{timeline.length} 条</span>
          </div>
          {ctxQuery.isLoading && !ctxQuery.data ? (
            <Spin size="small" />
          ) : timeline.length > 0 ? (
            <ul className="nw-timeline">
              {timeline.map((ev, i) => {
                const badge = TIMELINE_KIND_LABEL[ev.kind] ?? { text: ev.kind, color: "default" };
                return (
                  <li className="nw-timeline__row" key={`${ev.kind}-${ev.occurred_at}-${i}`}>
                    <span className="nw-timeline__date num">{formatShortDate(ev.occurred_at)}</span>
                    <Tag color={badge.color} bordered={false} style={{ marginInlineEnd: 0, fontSize: 10.5, flexShrink: 0 }}>
                      {badge.text}
                    </Tag>
                    {ev.content_id && onSelectContentId ? (
                      <a
                        className="nw-timeline__title"
                        href={ev.url ?? "#"}
                        onClick={(e) => {
                          e.preventDefault();
                          onSelectContentId(ev.content_id!);
                        }}
                      >
                        {ev.title}
                      </a>
                    ) : (
                      <span className="nw-timeline__title">{ev.title}</span>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : (
            <span className="nw-muted" style={{ fontSize: 12 }}>近 30 日暂无其它跨类关联事件</span>
          )}
        </div>
      )}

      <div className="nw-inspector__sec">
        <div className="nw-inspector__label">
          <span>投研状态与私人批注</span>
          <span className="nw-muted" style={{ fontWeight: 400 }}>仅当前账号可见</span>
        </div>
        <Segmented
          size="small"
          block
          value={status}
          onChange={(v) => setStatus(v as ContentStateStatus)}
          options={[
            { label: "已读", value: "read" },
            { label: "待深入", value: "processed" },
            { label: "已归档", value: "archived" },
            { label: "忽略", value: "ignored" },
          ]}
        />
        <Input.TextArea
          rows={3}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="写下你的逻辑验证点、风险提示或跟踪计划…"
          maxLength={2000}
        />
        <Space style={{ justifyContent: "space-between", width: "100%" }}>
          {snap ? (
            <Link to={`/me?tab=journal&symbol=${encodeURIComponent(snap.symbol)}&from=news`}>
              <Button size="small" icon={<EditOutlined />}>带入决策日志（记一笔）</Button>
            </Link>
          ) : <span />}
          <Button
            type="primary"
            size="small"
            icon={<SaveOutlined />}
            loading={saveMutation.isPending}
            onClick={() => saveMutation.mutate()}
          >
            保存状态与批注
          </Button>
        </Space>
      </div>
    </>
  );
}

export function ContentInspector({
  item,
  drawerMode = false,
  drawerOpen = false,
  onCloseDrawer,
  onSelectContentId,
}: ContentInspectorProps) {
  if (drawerMode) {
    return (
      <Drawer
        open={drawerOpen && item != null}
        onClose={onCloseDrawer}
        title="资讯验原与上下文"
        width={420}
        destroyOnClose
      >
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <InspectorBody item={item} onSelectContentId={onSelectContentId} />
        </div>
      </Drawer>
    );
  }
  return (
    <aside className="nw-inspector" data-testid="content-inspector">
      <InspectorBody item={item} onSelectContentId={onSelectContentId} />
    </aside>
  );
}
