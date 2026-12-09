import { GithubOutlined } from "@ant-design/icons";
import { APP_FOOTER_CONFIG } from "@/shared/ui";

const GITHUB_URL = "https://github.com/Zuixi/stock-bot";

/** 宣传页页脚：免责声明 + 版权 + GitHub（复用全局 APP_FOOTER_CONFIG） */
export function LandingFooter() {
  return (
    <footer className="landing-footer">
      <div className="landing-container landing-footer-inner">
        <span>{APP_FOOTER_CONFIG.shortDisclaimer}</span>
        <span>© {new Date().getFullYear()} {APP_FOOTER_CONFIG.brand}</span>
        <a href={GITHUB_URL} target="_blank" rel="noreferrer">
          <GithubOutlined />
          GitHub
        </a>
      </div>
    </footer>
  );
}
