import { Link, useSearchParams } from "react-router-dom";
import { Tabs, Typography } from "antd";
import { useMediaQuery } from "@/shared/ui";
import {
  DatafaceSection,
  MoneyflowSection,
  OverviewSection,
  PanoramaSection,
  SentimentSection,
} from "./sections";
import { LifecycleSection } from "./lifecycleSection";
import "./market.css";

/**
 * 行情中心（工作台式：左侧分区导航 + 右侧**只挂载当前分区**）。
 *
 * ## 为什么从"堆叠"改成"真过滤"（2026-11-12）
 *
 * 旧形态是六个分区**同页堆叠**，`?tab=` 只负责高亮 + 滚动定位。实测代价（1440×900，
 * 已部署栈）：
 * - 整页 **10,756px ≈ 12 屏**、42 张卡同时存在；
 * - 点任意 tab 只是 `scrollY` 跳过去，同屏永远有 2–3 个分区并存；
 * - **每个 tab 都挂载全部 42 卡** → 首屏并发约 20 个请求，读者还分不清"哪块是主"。
 *
 * 于是改成：导航留在左侧（`tabPosition="left"`，仍是 antd `Tabs` ⟹ `role=tab` /
 * `aria-selected` / `[data-testid="market-tabs"]` 的 DOM 契约不变，既有 e2e 的点击方式照旧），
 * 右侧**只渲染 `tab` 对应的那一个分区**。收益：单屏高度从 12 屏降到 2–5 屏，
 * 首屏请求数降到该分区自己的 2–6 个，"信息独立"由结构保证而不是靠读者自律。
 *
 * ## 契约
 * - `?tab=<key>` 仍是当前分区的**唯一真相**（可分享、可回退）；默认分区不写参数，
 *   保住既有 `navigate("/market")` 与 `toHaveURL(/\/market$/)` 的语义。
 * - 首屏（深链 `?tab=sentiment`）直接渲染该分区，不做滚动动画（没有"跳到别处"这回事了）。
 * - 窄屏（`<768px`）导航退回横向（`tabPosition="top"`）：左栏在手机上会把正文压到 300px。
 */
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

const isSectionKey = (value: string | null): value is SectionKey =>
  value != null && SECTION_KEYS.includes(value as SectionKey);

export default function MarketPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  // 认不出的 `?tab=`（手改 URL / 旧链接）一律落回默认分区，不渲染空白页
  const raw = searchParams.get("tab");
  const tab: SectionKey = isSectionKey(raw) ? raw : "overview";
  const setTab = (key: string) => {
    setSearchParams(key === "overview" ? {} : { tab: key }, { replace: true });
    // app-shell 起唯一滚动容器是 MainLayout 的 `Content`（body 不滚）：切分区必须回顶部，
    // 否则从几千像素深处切 tab 会落在新分区的中间。e2e marketLayout 用「滚到底再切」钉住。
    document.querySelector(".ant-layout-content")?.scrollTo({ top: 0 });
  };

  const isNarrow = useMediaQuery("(max-width: 767px)");

  return (
    <div className="market-page">
      <div className="market-page-head">
        <Typography.Title level={4} style={{ margin: 0 }}>
          行情中心
        </Typography.Title>
        {/* 副标题由导航 labels 推导（同一份列表渲染两处时必须同源，否则加/删分区必然漂移）。 */}
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
          {NAV.map((i) => i.label).join(" · ")}
        </Typography.Text>
        {/* 数据版图整块迁出工作台后的补偿入口（12 = 只读巡检域；实测口径见 e2e/marketTrust）。 */}
        <Link className="market-page-head__sources" to="/market/data-sources">
          数据覆盖 8 个域 · 查看来源 →
        </Link>
        <Link className="market-page-head__link" to="/market/regulatory">
          监管异动雷达 →
        </Link>
      </div>

      <div className="market-workbench" data-active={tab}>
        <Tabs
          className="market-workbench__rail"
          data-testid="market-tabs"
          tabPosition={isNarrow ? "top" : "left"}
          activeKey={tab}
          onChange={setTab}
          // 导航没有 children：正文由下面按 `tab` **单挂载**。AntD 仍会渲染一个空
          // content-holder，CSS 里已把它藏掉（否则左栏底部会留一块空白）。
          items={NAV.map(({ key, label }) => ({ key, label }))}
        />
        {/* 只挂载当前分区：不渲染的分区不发请求、不占高度、不参与布局。
            ⚠️ 不要改回 `<XxxSection />` 全量堆叠——那正是 12 屏杂乱形态的成因；
            e2e 用「切到某 tab 后**只有该分区**存在」的断言把它钉住了。 */}
        <div className="market-workbench__pane">
          {tab === "overview" ? <OverviewSection /> : null}
          {tab === "panorama" ? <PanoramaSection /> : null}
          {tab === "moneyflow" ? <MoneyflowSection /> : null}
          {tab === "lifecycle" ? <LifecycleSection /> : null}
          {tab === "sentiment" ? <SentimentSection /> : null}
          {tab === "dataface" ? <DatafaceSection /> : null}
        </div>
      </div>
    </div>
  );
}
