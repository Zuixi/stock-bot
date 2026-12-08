import type { CSSProperties } from "react";
import { AutoComplete, Input } from "antd";
import { SearchOutlined } from "@ant-design/icons";
import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { fetchStocksMerged } from "@/shared/api/stocks";

export interface SearchBarProps {
  placeholder?: string;
  size?: "small" | "middle" | "large";
  className?: string;
  style?: CSSProperties;
  testId?: string;
}

export function SearchBar({
  placeholder = "搜索代码/名称",
  size = "middle",
  className,
  style,
  testId = "global-search",
}: SearchBarProps = {}) {
  const [keyword, setKeyword] = useState("");
  const [debounced, setDebounced] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(keyword.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [keyword]);

  const { data } = useQuery({
    queryKey: ["search-stocks", debounced],
    queryFn: () => fetchStocksMerged({ keyword: debounced, page_size: 30 }),
    enabled: debounced.length > 0,
  });

  const options = useMemo(() => {
    if (!debounced) return [];
    const kw = debounced.toLowerCase();
    return (data?.items ?? [])
      .filter((s) => s.symbol.toLowerCase().includes(kw) || s.name.toLowerCase().includes(kw))
      .slice(0, 8)
      .map((s) => ({
        value: s.symbol,
        label: (
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <span>{s.name}</span>
            <span style={{ color: "var(--text-secondary)", fontFamily: "monospace" }}>{s.symbol}</span>
          </div>
        ),
      }));
  }, [debounced, data]);

  return (
    <AutoComplete
      data-testid={testId}
      className={className}
      options={options}
      onSelect={(val) => { navigate(`/company/${val}`); setKeyword(""); }}
      onSearch={setKeyword}
      value={keyword}
      // 默认固定 220px：顶栏的剩余空间由导航外壳吃掉（导航靠右）；首页等独立场景可通过 style 覆写宽度。
      style={{ width: 220, ...style }}
    >
      <Input
        prefix={<SearchOutlined />}
        placeholder={placeholder}
        allowClear
        size={size}
      />
    </AutoComplete>
  );
}
