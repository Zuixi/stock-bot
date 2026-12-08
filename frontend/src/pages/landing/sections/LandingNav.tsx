import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ThemeToggle } from "@/shared/ui";
import { useAuthStore } from "@/features/auth/store";
import { UserMenu } from "@/features/auth/components/UserMenu";
import { CtaButton } from "./CtaButton";

/** 行情为主：导航锚点指向首页五大行情区块 */
const NAV_ANCHORS = [
  { id: "pulse", label: "脉搏" },
  { id: "rankings", label: "榜单" },
  { id: "sectors", label: "板块" },
  { id: "money", label: "资金" },
  { id: "news", label: "快讯" },
] as const;

/** 首页吸顶工具导航：毛玻璃半透明表面，滚动后加深边框与层次；去掉未登录态重复的「登录」按钮。 */
export function LandingNav() {
  const [scrolled, setScrolled] = useState(false);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const isAuthReady = useAuthStore((s) => s.isAuthReady);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header className={scrolled ? "landing-nav landing-nav--scrolled" : "landing-nav"}>
      <div className="landing-nav-inner">
        <a className="landing-nav-logo" href="#hero" aria-label="StockBot 首页">
          <span className="landing-nav-mark" aria-hidden="true" />
          <span>StockBot</span>
        </a>
        <nav className="landing-nav-links" aria-label="行情台区块导航">
          {NAV_ANCHORS.map((a) => (
            <a key={a.id} className="landing-nav-link" href={`#${a.id}`}>
              {a.label}
            </a>
          ))}
        </nav>
        <div className="landing-nav-actions">
          {isAuthReady && !isAuthenticated && (
            <Link className="landing-nav-portal-link" to="/market">
              行情中心
            </Link>
          )}
          <ThemeToggle />
          {isAuthReady && isAuthenticated && <UserMenu />}
          <CtaButton testId="landing-cta" />
        </div>
      </div>
    </header>
  );
}
