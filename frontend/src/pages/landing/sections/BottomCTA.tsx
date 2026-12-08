import { useAuthStore } from "@/features/auth/store";
import { CtaButton } from "./CtaButton";

/**
 * 底部轻量门户引导条（取代旧版冗长的 AccountPerks 进度条 + 96px 大留白 BottomCTA）。
 *
 * 按登录态动态切换标题，不再对已登录用户显示「登录工作台」；明确传递「行情免登录公开 + 账号邀请制」口径。
 */
export function BottomCTA() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const isAuthReady = useAuthStore((s) => s.isAuthReady);
  const loggedIn = isAuthReady && isAuthenticated;

  return (
    <section className="landing-callout" aria-label="账号能力">
      <div className="landing-container">
        <div className="landing-callout-card">
          <div className="landing-callout-copy">
            <h2 className="landing-callout-title">
              {loggedIn ? "进入完整行业投研工作台" : "全市场公开行情免登录浏览，受邀账号解锁个性化投研"}
            </h2>
            <p className="landing-callout-sub">
              {loggedIn
                ? "随时管理自选股与自定义标签，深入查看申万行业下钻与周期研判模型。"
                : "免登录即可实时查看指数、榜单、资金流与 31 个申万行业；账号采用邀请制开通，支持自选多端同步与周期信号跟踪。"}
            </p>
          </div>
          <div className="landing-callout-action">
            <CtaButton testId="landing-cta-bottom" size="large" />
          </div>
        </div>
      </div>
    </section>
  );
}
