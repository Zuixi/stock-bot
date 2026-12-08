import { Link } from "react-router-dom";
import { SearchBar } from "@/features/search/components/SearchBar";
import { CtaButton } from "./CtaButton";

const TRUST_ITEMS = ["申万 31 个一级行业", "5,500+ 只个股", "多源交叉验证"];

const QUICK_LINKS = [
  { to: "/market", label: "行情全景" },
  { to: "/market/industry", label: "申万行业" },
  { to: "/market/global", label: "全球指数" },
  { to: "/market/heatmap", label: "市场热力图" },
] as const;

/**
 * 门户式首屏（方案 A）：左对齐品牌定位 + 右侧全局搜索与快捷入口。
 *
 * 告别旧版 126px 居中压缩条幅与营销割裂：与下方 1280px 行情工作台共用左对齐视觉轴线，
 * 首屏直接提供个股搜索与高频行情入口（不含猪智投专题块）。
 */
export function CompactHero() {
  return (
    <section id="hero" className="landing-hero">
      <div className="landing-container landing-hero-inner">
        <div className="landing-hero-copy">
          <h1 className="landing-hero-h1">把一个行业，研究透。</h1>
          <p className="landing-hero-sub">基于官方产能数据与周期模型的 A 股行业投研工作台</p>
          <div className="landing-hero-trust">
            {TRUST_ITEMS.map((t) => (
              <span key={t} className="landing-hero-trust-item">
                <span className="landing-hero-trust-dot" />
                {t}
              </span>
            ))}
          </div>
        </div>

        <div className="landing-hero-dock">
          <SearchBar
            testId="landing-search"
            size="large"
            className="landing-hero-search"
            style={{ width: "100%" }}
            placeholder="搜索股票代码或名称，如 600519 / 贵州茅台"
          />
          <div className="landing-hero-dock-foot">
            <div className="landing-hero-shortcuts" aria-label="快捷入口">
              {QUICK_LINKS.map((item) => (
                <Link key={item.to} to={item.to} className="landing-hero-shortcut">
                  {item.label}
                </Link>
              ))}
            </div>
            <div className="landing-hero-cta-row">
              <CtaButton testId="landing-cta-hero" size="middle" />
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
