import "./landing.css";
import { SectionCard } from "@/shared/ui";
import { RankingMatrix } from "@/features/market/components/RankingMatrix";
import { SectorFlow } from "@/features/market/components/SectorFlow";
import { MoneySentiment } from "@/features/market/components/MoneySentiment";
import { MarketNewsFeed } from "@/features/market/components/MarketNewsFeed";
import { LandingNav } from "./sections/LandingNav";
import { CompactHero } from "./sections/CompactHero";
import { MarketPulse } from "./sections/MarketPulse";
import { IndustryGrid } from "./sections/IndustryGrid";
import { BottomCTA } from "./sections/BottomCTA";
import { LandingFooter } from "./sections/LandingFooter";

/**
 * StockBot 公开行情与行业投研门户首页（方案 A，免登录独立布局不套 MainLayout）。
 *
 * 布局结构：
 * 1. 吸顶导航 + 左对齐门户首屏（品牌定位 + 全局个股搜索 + 快捷入口，不含猪智投专题块）
 * 2. 全宽实时市场脉搏（8 指数迷你走势卡 + 左右分栏涨跌宽度与 11 桶分布）
 * 3. 2:1 非对称工作台栅格（左主栏：今日榜单 2×5 + 行业与资金；右副栏：资金与情绪 + 快讯公告流）
 * 4. 申万 31 行业全景卡 + 极简底部账号能力引导条 + 页脚
 *
 * 彻底移除旧版拼接在行情台之后的营销落地页冗余（ValueProps / 静态假 ProductShowcase / 进度条 AccountPerks），
 * 整页保持纯产品质感与独立降级能力。
 */
export default function LandingPage() {
  return (
    <div className="landing-root">
      <LandingNav />
      <main>
        <CompactHero />

        <section className="landing-market">
          <div className="landing-container landing-market-inner">
            <SectionCard id="pulse" title="实时市场脉搏" moreHref="/market" moreText="进入行情页">
              <MarketPulse />
            </SectionCard>

            <div className="landing-bento-grid">
              <div className="landing-bento-main">
                <RankingMatrix />
                <SectionCard id="sectors" title="行业与资金" moreHref="/market/industry" moreText="行业中心">
                  <SectorFlow />
                </SectionCard>
              </div>
              <aside className="landing-bento-side">
                <SectionCard id="money" title="资金与情绪" moreHref="/market?tab=moneyflow" moreText="资金流向">
                  <MoneySentiment />
                </SectionCard>
                <SectionCard id="news" title="快讯" moreHref="/market?tab=dataface" moreText="全部公告">
                  <MarketNewsFeed />
                </SectionCard>
              </aside>
            </div>

            <IndustryGrid />
          </div>
        </section>

        <BottomCTA />
      </main>
      <LandingFooter />
    </div>
  );
}
