import { Layout } from "antd";

const { Footer } = Layout;

/** 全局底栏统一配置（全站固定底栏，单一事实源） */
export const APP_FOOTER_CONFIG = {
  shortDisclaimer: "本站数据仅供参考，不构成投资建议",
  disclaimer: "本站数据仅供参考，不构成投资建议。数据来源可能存在延迟，请以交易所实时数据为准。",
  brand: "StockBot",
} as const;

export function AppFooter() {
  return (
    <Footer
      data-testid="app-footer"
      style={{
        flex: "none",
        textAlign: "center",
        color: "var(--text-secondary)",
        fontSize: 12,
        padding: "7px 24px",
        lineHeight: "18px",
        background: "var(--bg-panel)",
        borderTop: "1px solid var(--border)",
        zIndex: 20,
      }}
    >
      {APP_FOOTER_CONFIG.disclaimer} {APP_FOOTER_CONFIG.brand} ©{new Date().getFullYear()}
    </Footer>
  );
}
