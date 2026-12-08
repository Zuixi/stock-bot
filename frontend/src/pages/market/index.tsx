import { Link, useSearchParams } from "react-router-dom";
import { Tabs, Typography } from "antd";
import { useMediaQuery } from "@/shared/ui";
import { DatafaceSection, MoneyflowSection, OverviewSection, PanoramaSection, SentimentSection } from "./sections";
import { LifecycleSection } from "./lifecycleSection";
import "./market.css";

const NAV = [
  { key: "overview", label: "指数总览" },
  { key: "panorama", label: "A股全景" },
  { key: "moneyflow", label: "资金流向" },
  { key: "lifecycle", label: "热度追踪" },
  { key: "sentiment", label: "短线情绪" },
  { key: "dataface", label: "数据面" },
] as const;

type SectionKey = (typeof NAV)[number]["key"];
const SECTION_KEYS = NAV.map((item) => item.key) as readonly SectionKey[];
const isSectionKey = (value: string | null): value is SectionKey => value != null && SECTION_KEYS.includes(value as SectionKey);

export default function MarketPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const raw = searchParams.get("tab");
  const tab: SectionKey = isSectionKey(raw) ? raw : "overview";
  const setTab = (key: string) => {
    setSearchParams(key === "overview" ? {} : { tab: key }, { replace: true });
    document.querySelector(".ant-layout-content")?.scrollTo({ top: 0 });
  };
  const isNarrow = useMediaQuery("(max-width: 767px)");

  return (
    <div className="market-page">
      <div className="market-page-head">
        <Typography.Title level={4} style={{ margin: 0 }}>行情中心</Typography.Title>
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>{NAV.map((i) => i.label).join(" · ")}</Typography.Text>
        <Link className="market-page-head__sources" to="/market/data-sources">数据覆盖 8 个域 · 查看来源 →</Link>
        <Link className="market-page-head__link" to="/market/regulatory">监管异动雷达 →</Link>
      </div>

      <div className="market-workbench" data-active={tab}>
        <Tabs
          className="market-workbench__rail"
          data-testid="market-tabs"
          tabPosition={isNarrow ? "top" : "left"}
          activeKey={tab}
          onChange={setTab}
          items={NAV.map(({ key, label }) => ({ key, label }))}
        />
        <div className="market-workbench__pane">
          {tab === "overview" && <OverviewSection />}
          {tab === "panorama" && <PanoramaSection />}
          {tab === "moneyflow" && <MoneyflowSection />}
          {tab === "lifecycle" && <LifecycleSection />}
          {tab === "sentiment" && <SentimentSection />}
          {tab === "dataface" && <DatafaceSection />}
        </div>
      </div>
    </div>
  );
}
