import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button } from "antd";
import {
  AimOutlined,
  ArrowRightOutlined,
  BulbFilled,
  CompassOutlined,
  FundOutlined,
  FundProjectionScreenOutlined,
  GithubOutlined,
  SafetyCertificateOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import "./landing.css";
import { FreshnessNote, SectionCard, ThemeToggle } from "@/shared/ui";
import { useTheme } from "@/app/theme-context";
import { useAuthStore } from "@/features/auth/store";
import { UserMenu } from "@/features/auth/components/UserMenu";
import { fetchDistribution } from "@/shared/api/market";
import { fetchGlobalIndices } from "@/shared/api/marketData";
import { DistributionBars, type DistributionBucket } from "@/features/market/components/DistributionBars";
import { pickCoreIndices } from "@/features/market/components/coreIndices";
import { useMarketPolling } from "@/features/market/hooks/useMarketPolling";
import { RankingMatrix } from "@/features/market/components/RankingMatrix";
import { SectorFlow } from "@/features/market/components/SectorFlow";
import { MoneySentiment } from "@/features/market/components/MoneySentiment";
import { MarketNewsFeed } from "@/features/market/components/MarketNewsFeed";
import { SwIndustryGrid } from "@/features/market/components/SwIndustryGrid";

const NAV_ANCHORS = [
  { id: "pulse", label: "脉搏" },
  { id: "rankings", label: "榜单" },
  { id: "sectors", label: "板块" },
  { id: "money", label: "资金" },
  { id: "news", label: "快讯" },
] as const;

const TRUST_ITEMS = ["申万 31 个一级行业", "5,500+ 只个股", "多源交叉验证"];
const TICKER_COUNT = 8;
const UP_RANGES = ["0~1%", "1~3%", "3~5%", ">5%", "涨停"];
const DOWN_RANGES = ["跌停", ">-7%", "-5~-7%", "-3~-5%", "-1~-3%", "0~-1%"];

const VALUE_PROPS = [
  { icon: <CompassOutlined />, title: "周期判定", desc: "产能、价格与利润三线索交叉定位，把行业放进繁荣、衰退、萧条、复苏四阶段坐标——而非靠盘感猜顶底。" },
  { icon: <ThunderboltOutlined />, title: "信号与仓位", desc: "规则引擎产出买卖信号与仓位建议，每条信号可回溯触发依据；历史信号全部留痕，随时复盘验证。" },
  { icon: <SafetyCertificateOutlined />, title: "数据权威性", desc: "多源交叉验证且关键指标逐条可溯源，口径与更新频率如实标注，数字可追责。" },
];

const MOCK_PHASES = [
  { name: "繁荣", desc: "价格高位 · 产能扩张" },
  { name: "衰退", desc: "盈利收窄 · 库存累积" },
  { name: "萧条", desc: "深度亏损 · 产能出清", active: true },
  { name: "复苏", desc: "价格回升 · 补栏启动" },
];
const MOCK_BADGES = ["已核验", "已溯源", "待复核"];
const FLOW: Array<{ step: string; title: string; desc: string; icon: ReactNode }> = [
  { step: "原料", title: "指标带", desc: "生猪价格、能繁母猪存栏、猪粮比等关键指标横向排布，溯源徽章一眼可辨。", icon: <FundProjectionScreenOutlined /> },
  { step: "研判", title: "周期相位条", desc: "繁荣 → 衰退 → 萧条 → 复苏四阶段实时定位，当前相位高亮并给出判定依据。", icon: <FundOutlined /> },
  { step: "结论", title: "信号面板", desc: "买卖信号与仓位建议联动展示，历史信号可回溯——每个结论都能拆开看触发条件。", icon: <BulbFilled /> },
  { step: "执行", title: "仓位建议", desc: "信号落到可执行的分批仓位，规则计算而非主观判断，并随信号自动更新。", icon: <AimOutlined /> },
];

const PERKS = [
  { tier: "公开行情", tierSub: "免登录", items: "实时指数脉搏 · 涨跌分布 · 申万 31 行业全景 · 个股详情", fill: 0.34 },
  { tier: "受邀账号", tierSub: "邀请制", items: "+ 自选股跟踪 · 自定义标签 · 多设备同步 · 周期信号提醒 · 行业投研工作台", fill: 0.67 },
  { tier: "持续建设中", tierSub: "路线图", items: "更多行业投研工作台（周期方法可复制）· 数据域扩展 · 信号回测增强", fill: 1 },
];

const fmtFixed = (v: number, grouping = true) =>
  v.toLocaleString(grouping ? "zh-CN" : "en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: grouping });

function CtaButton({ testId, size = "middle" }: { testId?: string; size?: "middle" | "large" }) {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const ready = useAuthStore((s) => s.isAuthReady);
  const navigate = useNavigate();
  const to = isAuthenticated ? "/market" : "/login";
  return (
    <Button
      type="primary" size={size} data-testid={testId} icon={<ArrowRightOutlined />} iconPosition="end"
      style={ready ? undefined : { visibility: "hidden" }} onClick={() => navigate(to)}
    >
      {isAuthenticated ? "进入工作台" : "登录"}
    </Button>
  );
}

function LandingNav() {
  const [scrolled, setScrolled] = useState(false);
  const navigate = useNavigate();
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const isAuthReady = useAuthStore((s) => s.isAuthReady);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header className={scrolled ? "landing-nav landing-nav--scrolled" : "landing-nav"}>
      <div className="landing-nav-inner">
        <a className="landing-nav-logo" href="#hero" aria-label="StockBot 首页">StockBot</a>
        <nav className="landing-nav-links" aria-label="行情台区块导航">
          {NAV_ANCHORS.map((a) => <a key={a.id} className="landing-nav-link" href={`#${a.id}`}>{a.label}</a>)}
        </nav>
        <div className="landing-nav-actions">
          <ThemeToggle />
          {isAuthReady && (isAuthenticated ? <UserMenu /> : <Button type="text" onClick={() => navigate("/login")}>登录</Button>)}
          <CtaButton testId="landing-cta" />
        </div>
      </div>
    </header>
  );
}

function MarketPulse() {
  const { colors } = useTheme();
  const { refetchInterval: indexInterval } = useMarketPolling("global-index");
  const { refetchInterval } = useMarketPolling();

  const indicesQuery = useQuery({ queryKey: ["market", "global-indices"], queryFn: fetchGlobalIndices, refetchInterval: indexInterval });
  const distQuery = useQuery({ queryKey: ["market", "distribution"], queryFn: fetchDistribution, refetchInterval });

  const indices = indicesQuery.data ? pickCoreIndices(indicesQuery.data, TICKER_COUNT) : [];
  const dist = distQuery.data?.items ?? [];
  const hasDist = dist.length > 0;
  const buckets: DistributionBucket[] = hasDist
    ? dist.map((d) => ({ label: d.range, count: d.count, direction: UP_RANGES.includes(d.range) ? "up" : DOWN_RANGES.includes(d.range) ? "down" : "flat" }))
    : [];
  const sumOf = (ranges: string[]) => dist.filter((d) => ranges.includes(d.range)).reduce((s, d) => s + d.count, 0);
  const up = hasDist ? sumOf(UP_RANGES) : null;
  const down = hasDist ? sumOf(DOWN_RANGES) : null;

  return (
    <div className="landing-pulse-body">
      {indicesQuery.isLoading ? (
        <div className="landing-ticker-row">
          {Array.from({ length: TICKER_COUNT }, (_, i) => <div key={i} className="landing-skeleton" style={{ height: 92 }} />)}
        </div>
      ) : indices.length > 0 ? (
        <>
          <div className="landing-ticker-row">
            {indices.map((idx) => {
              const pct = idx.pctChange;
              const bg = pct == null || pct === 0 ? colors.flat : pct > 0 ? colors.up : colors.down;
              return (
                <div key={idx.tsCode} className="landing-ticker index-ticker">
                  <div className="landing-ticker-name" title={idx.name}>{idx.name}</div>
                  <div className="landing-ticker-price num">{idx.price != null ? fmtFixed(idx.price) : "--"}</div>
                  <span className="landing-ticker-chip num" style={{ background: bg }}>
                    {pct != null ? `${pct > 0 ? "+" : ""}${fmtFixed(pct, false)}%` : "--"}
                  </span>
                </div>
              );
            })}
          </div>
          <div className="landing-pulse-caption">指数实时快照 · 每 60 秒自动刷新</div>
        </>
      ) : (
        <div className="landing-placeholder">行情数据暂不可用，请稍后重试</div>
      )}

      {buckets.length > 0 && (
        <div className="landing-pulse-dist">
          <div className="landing-pulse-dist-title">当日涨跌分布（日度 / T+1）</div>
          <FreshnessNote asOf={distQuery.data?.asOf} quality={distQuery.data?.asOfQuality} />
          <DistributionBars buckets={buckets} />
        </div>
      )}

      <div className="landing-pulse-summary">
        <span>
          {up != null && down != null ? (
            <>当日 A 股（T+1）：上涨 <b className="num" style={{ color: colors.up }}>{up.toLocaleString()}</b> · 下跌 <b className="num" style={{ color: colors.down }}>{down.toLocaleString()}</b></>
          ) : distQuery.isLoading ? "正在汇总当日涨跌分布…" : "当日涨跌分布暂不可用"}
        </span>
        <span>涨跌分布为当日收盘口径（T+1），与市场页同源</span>
      </div>
    </div>
  );
}

export default function LandingPage() {
  return (
    <div className="landing-root">
      <LandingNav />
      <main>
        <section id="hero" className="landing-hero landing-hero--compact">
          <div className="landing-container landing-hero-inner">
            <h1 className="landing-hero-h1">把一个行业，研究透。</h1>
            <p className="landing-hero-sub">基于官方产能数据与周期模型的 A 股行业投研工作台</p>
            <div className="landing-hero-trust">
              {TRUST_ITEMS.map((t) => (
                <span key={t} className="landing-hero-trust-item"><span className="landing-hero-trust-dot" />{t}</span>
              ))}
            </div>
            <div className="landing-hero-cta-row"><CtaButton testId="landing-cta-hero" size="large" /></div>
          </div>
        </section>

        <section className="landing-market">
          <div className="landing-container landing-market-inner">
            <SectionCard id="pulse" title="实时市场脉搏" moreHref="/market" moreText="进入行情页"><MarketPulse /></SectionCard>
            <RankingMatrix />
            <SectionCard id="sectors" title="行业与资金" moreHref="/market/industry"><SectorFlow /></SectionCard>
            <SectionCard id="money" title="资金与情绪"><MoneySentiment /></SectionCard>
            <SectionCard id="news" title="快讯"><MarketNewsFeed /></SectionCard>
          </div>
        </section>

        <section className="landing-section" aria-label="核心价值">
          <div className="landing-container">
            <div className="landing-value-grid">
              {VALUE_PROPS.map((p) => (
                <div key={p.title} className="landing-value-card">
                  <div className="landing-value-icon">{p.icon}</div>
                  <h3 className="landing-value-title">{p.title}</h3>
                  <p className="landing-value-desc">{p.desc}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section id="product" className="landing-showcase">
          <div className="landing-container">
            <div className="landing-section-head">
              <h2 className="landing-section-title">工作台长什么样</h2>
              <p className="landing-section-sub">以首个行业实例「猪智投」为例——周期研究方法可复制到更多行业</p>
            </div>
            <div className="landing-showcase-grid">
              <div className="landing-mock" aria-label="工作台界面示意">
                <div className="landing-mock-head">
                  <span className="landing-mock-title">生猪养殖 · 猪智投</span>
                  <span className="landing-mock-live">● 周期实况</span>
                </div>
                <div className="landing-mock-strip">
                  {MOCK_PHASES.map((p) => (
                    <div key={p.name} className={p.active ? "landing-mock-phase landing-mock-phase--active" : "landing-mock-phase"}>
                      <div className="landing-mock-phase-name">{p.name}</div>
                      <div className="landing-mock-phase-desc">{p.desc}</div>
                    </div>
                  ))}
                </div>
                <div className="landing-mock-badges">
                  {MOCK_BADGES.map((b) => <span key={b} className="landing-mock-badge">{b}</span>)}
                </div>
                <div className="landing-mock-signal">
                  <div className="landing-mock-signal-title">当前信号</div>
                  <div className="landing-mock-signal-body"><BulbFilled style={{ fontSize: 13, marginRight: 6 }} />左侧布局建仓 · 建议仓位 2-3 成</div>
                  <div className="landing-mock-signal-reason">触发依据：能繁存栏连续回落 · 猪粮比处于深度亏损区间 · 产能出清信号出现</div>
                </div>
              </div>
              <ol className="landing-flow">
                {FLOW.map((f) => (
                  <li key={f.step} className="landing-flow__item" data-flow-step={f.step}>
                    <span className="landing-flow__marker" aria-hidden="true">{f.icon}</span>
                    <div className="landing-flow__body">
                      <div className="landing-flow__meta"><span className="landing-flow__step">{f.step}</span></div>
                      <h3 className="landing-flow__title">{f.title}</h3>
                      <p className="landing-flow__desc">{f.desc}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </section>

        <section id="industry" className="landing-section">
          <div className="landing-container">
            <div className="landing-section-head">
              <h2 className="landing-section-title">31 个一级行业，一网打尽</h2>
              <p className="landing-section-sub">颜色深浅 = 行业内个股数量，悬浮查看详情</p>
            </div>
            <SwIndustryGrid fallback="行业版图暂不可用——申万 31 个一级行业（农林牧渔、基础化工、机械设备、医药生物、电子……）免登录公开，请稍后重试" />
            <p className="landing-industry-footnote">首个深度行业：生猪养殖 → <Link to="/industry">猪智投</Link></p>
          </div>
        </section>

        <section className="landing-section" aria-label="账号能力">
          <div className="landing-container">
            <div className="landing-section-head">
              <h2 className="landing-section-title">现在能用什么</h2>
              <p className="landing-section-sub">不搞付费墙——行情数据全公开；账号采用邀请制，由管理员开通，解锁个性化与投研能力</p>
            </div>
            <div className="landing-perks">
              {PERKS.map((p) => (
                <div key={p.tier} className="landing-perk">
                  <div>
                    <div className="landing-perk-tier">{p.tier}</div>
                    <div className="landing-perk-tier-sub">{p.tierSub}</div>
                  </div>
                  <div>
                    <div className="landing-perk-items">{p.items}</div>
                    <div className="landing-perk-bar" aria-hidden><div className="landing-perk-bar-fill" style={{ width: `${p.fill * 100}%` }} /></div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="landing-bottom-cta">
          <div className="landing-container">
            <h2 className="landing-bottom-cta-title">登录工作台，开始你的第一次行业研究</h2>
            <CtaButton testId="landing-cta-bottom" size="large" />
          </div>
        </section>
      </main>
      <footer className="landing-footer">
        <div className="landing-container landing-footer-inner">
          <span>本站数据仅供参考，不构成投资建议</span>
          <span>© {new Date().getFullYear()} StockBot</span>
          <a href="https://github.com/Zuixi/stock-bot" target="_blank" rel="noreferrer"><GithubOutlined />GitHub</a>
        </div>
      </footer>
    </div>
  );
}
