import { useEffect, useRef } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Tabs, Typography } from "antd";
import {
  AShareSection,
  CommoditySection,
  DatafaceSection,
  FxSection,
  GlobalSection,
  SentimentSection,
  sectionAnchor,
} from "./sections";
import { LifecycleSection } from "./lifecycleSection";
import "./market.css";

/**
 * 行情中心（宏观到微观信息流：海外市场 → 大宗商品 → 外汇市场 → A股市场 → 数据面 → 短线情绪 → 热度追踪）。
 *
 * 契约保留：
 * - `?tab=<key>` 仍是当前分区的 URL 真相，导航仍是 antd `Tabs`（`data-testid="market-tabs"`）；
 * - 副标题由 `NAV` 同源推导，避免手写漂移；
 * - 兼容历史 `?tab=overview|panorama|moneyflow` 深链，自动映射到新分区。
 */
const SECTION_KEYS = [
  "global",
  "commodities",
  "fx",
  "ashare",
  "dataface",
  "sentiment",
  "lifecycle",
] as const;
type SectionKey = (typeof SECTION_KEYS)[number];

const NAV: Array<{ key: SectionKey; label: string }> = [
  { key: "global", label: "海外市场" },
  { key: "commodities", label: "大宗商品" },
  { key: "fx", label: "外汇市场" },
  { key: "ashare", label: "A股市场" },
  { key: "dataface", label: "数据面" },
  { key: "sentiment", label: "短线情绪" },
  { key: "lifecycle", label: "热度追踪" },
];

const LEGACY_TAB_ALIAS: Record<string, SectionKey> = {
  overview: "global",
  panorama: "ashare",
  moneyflow: "ashare",
};

const isSectionKey = (value: string | null): value is SectionKey =>
  value != null && (SECTION_KEYS as readonly string[]).includes(value);

function resolveTab(raw: string | null): SectionKey {
  if (isSectionKey(raw)) return raw;
  if (raw && raw in LEGACY_TAB_ALIAS) return LEGACY_TAB_ALIAS[raw];
  return "global";
}

export default function MarketPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const raw = searchParams.get("tab");
  const tab: SectionKey = resolveTab(raw);
  const setTab = (key: string) =>
    setSearchParams(key === "global" ? {} : { tab: key }, { replace: true });

  const firstRun = useRef(true);
  useEffect(() => {
    document
      .getElementById(sectionAnchor(tab))
      ?.scrollIntoView({ behavior: firstRun.current ? "auto" : "smooth", block: "start" });
    firstRun.current = false;
  }, [tab]);

  return (
    <div className="market-page">
      <div className="market-page-head">
        <Typography.Title level={4} style={{ margin: 0 }}>
          行情中心
        </Typography.Title>
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
          {NAV.map((i) => i.label).join(" · ")}
        </Typography.Text>
        <Link className="market-page-head__sources" to="/market/data-sources">
          数据覆盖 8 个域 · 查看来源 →
        </Link>
        <Link className="market-page-head__link" to="/market/regulatory">
          监管异动雷达 →
        </Link>
      </div>

      <Tabs
        className="market-page__nav"
        data-testid="market-tabs"
        activeKey={tab}
        onChange={setTab}
        items={NAV.map(({ key, label }) => ({ key, label }))}
      />

      <GlobalSection />
      <CommoditySection />
      <FxSection />
      <AShareSection />
      <DatafaceSection />
      <SentimentSection />
      <LifecycleSection />
    </div>
  );
}
