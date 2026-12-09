import { Button, Input, Segmented, Select, Switch } from "antd";
import { AppstoreOutlined, CheckCircleOutlined, FireOutlined, SearchOutlined, StarFilled, UnorderedListOutlined } from "@ant-design/icons";
import type { SubtypeChip } from "./newsMeta";

export interface NewsCommandBarProps {
  subtypes?: SubtypeChip[];
  activeSub: string;
  onSubChange: (sub: string) => void;
  watchOnly: boolean;
  onWatchOnlyChange: (v: boolean) => void;
  watchCount?: number;
  unreadOnly: boolean;
  onUnreadOnlyChange: (v: boolean) => void;
  highOnly: boolean;
  onHighOnlyChange: (v: boolean) => void;
  windowRange: "1d" | "3d" | "7d" | "30d" | "all";
  onWindowChange: (w: "1d" | "3d" | "7d" | "30d" | "all") => void;
  sortMode: "priority" | "published_at";
  onSortChange: (s: "priority" | "published_at") => void;
  viewMode: "feed" | "table";
  onViewModeChange: (v: "feed" | "table") => void;
  searchValue: string;
  onSearchChange: (q: string) => void;
  showIneffectiveToggle?: boolean;
  includeIneffective?: boolean;
  onIncludeIneffectiveChange?: (v: boolean) => void;
  onMarkPageRead?: () => void;
  markingRead?: boolean;
  canMarkPageRead?: boolean;
}

export function NewsCommandBar({
  subtypes,
  activeSub,
  onSubChange,
  watchOnly,
  onWatchOnlyChange,
  watchCount,
  unreadOnly,
  onUnreadOnlyChange,
  highOnly,
  onHighOnlyChange,
  windowRange,
  onWindowChange,
  sortMode,
  onSortChange,
  viewMode,
  onViewModeChange,
  searchValue,
  onSearchChange,
  showIneffectiveToggle,
  includeIneffective,
  onIncludeIneffectiveChange,
  onMarkPageRead,
  markingRead,
  canMarkPageRead,
}: NewsCommandBarProps) {
  return (
    <div className="nw-cmd">
      {subtypes && subtypes.length > 0 && (
        <div className="nw-cmd__row">
          <div className="nw-cmd__group" role="tablist" aria-label="子类筛选">
            {subtypes.map((chip) => (
              <button
                key={chip.value || "all"}
                type="button"
                role="tab"
                aria-selected={activeSub === chip.value}
                className={`nw-chip-btn ${activeSub === chip.value ? "nw-chip-btn--active" : ""}`}
                onClick={() => onSubChange(chip.value)}
              >
                {chip.label}
              </button>
            ))}
          </div>
          {showIneffectiveToggle && onIncludeIneffectiveChange && (
            <div className="nw-cmd__group" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
              <Switch
                size="small"
                checked={!!includeIneffective}
                onChange={onIncludeIneffectiveChange}
                data-testid="research-include-ineffective"
              />
              <span>显示被过滤研报</span>
            </div>
          )}
        </div>
      )}

      <div className="nw-cmd__row">
        <div className="nw-cmd__group">
          <button
            type="button"
            className={`nw-chip-btn nw-chip-btn--watch ${watchOnly ? "nw-chip-btn--active" : ""}`}
            onClick={() => onWatchOnlyChange(!watchOnly)}
            data-testid="filter-watchlist-only"
          >
            <StarFilled />
            <span>仅看自选</span>
            {watchCount != null && watchCount > 0 && <span className="num">({watchCount})</span>}
          </button>
          <button
            type="button"
            className={`nw-chip-btn ${unreadOnly ? "nw-chip-btn--active" : ""}`}
            onClick={() => onUnreadOnlyChange(!unreadOnly)}
          >
            仅未读
          </button>
          <button
            type="button"
            className={`nw-chip-btn nw-chip-btn--high ${highOnly ? "nw-chip-btn--active" : ""}`}
            onClick={() => onHighOnlyChange(!highOnly)}
          >
            <FireOutlined />
            <span>重点/异动</span>
          </button>
          <Select
            size="small"
            value={windowRange}
            onChange={onWindowChange}
            style={{ width: 92 }}
            options={[
              { label: "近 24h", value: "1d" },
              { label: "近 3 日", value: "3d" },
              { label: "近 7 日", value: "7d" },
              { label: "近 30 日", value: "30d" },
              { label: "全部时间", value: "all" },
            ]}
          />
          <Select
            size="small"
            value={sortMode}
            onChange={onSortChange}
            style={{ width: 102 }}
            options={[
              { label: "权威优先", value: "priority" },
              { label: "最新发布", value: "published_at" },
            ]}
          />
          <Input
            size="small"
            allowClear
            prefix={<SearchOutlined style={{ color: "var(--text-secondary)" }} />}
            placeholder="搜股票/代码/行业/标题"
            value={searchValue}
            onChange={(e) => onSearchChange(e.target.value)}
            style={{ width: 200 }}
          />
        </div>

        <div className="nw-cmd__group">
          <Segmented
            size="small"
            value={viewMode}
            onChange={(v) => onViewModeChange(v as "feed" | "table")}
            options={[
              { value: "feed", icon: <AppstoreOutlined />, label: "流式" },
              { value: "table", icon: <UnorderedListOutlined />, label: "对比表" },
            ]}
          />
          {onMarkPageRead && (
            <Button
              size="small"
              icon={<CheckCircleOutlined />}
              disabled={!canMarkPageRead}
              loading={markingRead}
              onClick={onMarkPageRead}
            >
              本页标已读
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
