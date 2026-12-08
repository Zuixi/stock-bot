import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { fetchConceptsBySymbol } from "@/shared/api/concept";
import { fetchStockSwTags } from "@/shared/api/swIndustry";
import { ChangeText, useIsNarrowViewport } from "@/shared/ui";
import type { Exchange } from "@/shared/types";
import { CustomSwTags } from "./CustomSwTags";
import { UserTags } from "./UserTags";
import "./stock-detail.css";

const TAG_COLORS: Record<number, string> = { 2: "blue", 3: "purple" };

export function StockTagRow({ exchange, symbol }: { exchange: Exchange; symbol: string }) {
  const navigate = useNavigate();
  const narrow = useIsNarrowViewport();
  const [expanded, setExpanded] = useState(false);

  const { data: swTags = [], isError: swTagsError } = useQuery({
    queryKey: ["stock-sw-tags", exchange, symbol],
    queryFn: () => fetchStockSwTags(exchange, symbol),
    staleTime: 5 * 60_000,
  });
  const { data: conceptData, isError: conceptError } = useQuery({
    queryKey: ["stock-concepts", symbol],
    queryFn: () => fetchConceptsBySymbol(symbol),
    staleTime: 300_000,
  });

  const conceptItems = conceptData?.items ?? [];
  const max = narrow ? 2 : 8;
  const swShown = expanded ? swTags : swTags.slice(0, max);
  const conceptShown = expanded ? conceptItems : conceptItems.slice(0, Math.max(0, max - swShown.length));
  const hiddenCount = swTags.length + conceptItems.length - swShown.length - conceptShown.length;

  return (
    <div className="stock-tag-row" data-testid="stock-tag-row">
      {swShown.length > 0 && (
        <>
          <span className="stock-tag-row__label">分类</span>
          {swShown.map((t) => <Tag key={t.industryCode} color={TAG_COLORS[t.level] ?? "default"}>{t.industryName}</Tag>)}
        </>
      )}
      <CustomSwTags exchange={exchange} symbol={symbol} variant="controls" />
      <UserTags exchange={exchange} symbol={symbol} />
      {conceptShown.length > 0 && (
        <span className="stock-tag-row__group" data-testid="concept-tags">
          <span className="stock-tag-row__label">所属概念</span>
          {conceptShown.map((item) => (
            <Tag key={item.board_code} style={{ cursor: "pointer" }} onClick={() => navigate(`/market/concept/${item.board_code}`)}>
              {item.board_name}
              {item.pct_change != null && <> <ChangeText value={item.pct_change} /></>}
            </Tag>
          ))}
        </span>
      )}
      {(hiddenCount > 0 || expanded) && (
        <Tag.CheckableTag checked={expanded} onChange={() => setExpanded((p) => !p)}>
          {expanded ? "收起" : `+${hiddenCount}`}
        </Tag.CheckableTag>
      )}
      {swTagsError && (
        <Typography.Text type="secondary" style={{ fontSize: 12 }} data-testid="sw-tags-error">分类标签加载失败</Typography.Text>
      )}
      {!swTags.length && !swTagsError && !conceptItems.length && !conceptError && (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>暂无分类标签</Typography.Text>
      )}
    </div>
  );
}
