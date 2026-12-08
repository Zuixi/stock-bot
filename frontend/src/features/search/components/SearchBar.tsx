import { AutoComplete, Input } from "antd";
import { SearchOutlined } from "@ant-design/icons";
import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { fetchStocksMerged } from "@/shared/api/stocks";

export function SearchBar() {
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
      data-testid="global-search"
      options={options}
      onSelect={(val) => { navigate(`/company/${val}`); setKeyword(""); }}
      onSearch={setKeyword}
      value={keyword}
      style={{ width: 220 }}
    >
      <Input prefix={<SearchOutlined />} placeholder="搜索代码/名称" allowClear size="middle" />
    </AutoComplete>
  );
}
