import { Tag, Tooltip } from "antd";
import { InfoCircleOutlined, RightOutlined } from "@ant-design/icons";
import type { CompanyAnalysis } from "@/shared/api/company";
import { fmtFixed, fmtMultiple, fmtRatioX, fmtSigned, fmtYi } from "@/shared/ui";
import "../company.css";

interface Props {
  analysis: CompanyAnalysis;
  onClickRedFlags?: () => void;
  onClickComps?: () => void;
}

const FINANCIAL_SW_L1 = new Set(["银行", "非银金融"]);

export function EnterpriseValueStrip({ analysis, onClickRedFlags, onClickComps }: Props) {
  const ev = analysis.enterprise_value;
  const peers = analysis.peers;
  const swL1Name = analysis.sw_chain.find((n) => n.level === 1)?.name ?? null;
  const isFinancial =
    (swL1Name != null && FINANCIAL_SW_L1.has(swL1Name)) ||
    analysis.red_flags.some((f) => f.key === "financial_sector_caliber");

  const selfPeer = peers.peers.find((p) => p.is_self);
  const latestDupont = analysis.dupont[0];
  const shareholderYield = ev.total_shareholder_yield_pct ?? ev.dv_ratio;

  const hasAny =
    isFinancial ||
    ev.ev_yi != null ||
    ev.net_debt_yi != null ||
    ev.cash_to_short_debt != null ||
    peers.pe_premium_pct != null ||
    shareholderYield != null;

  if (!hasAny) return null;

  const renderRedFlagCell = () => {
    const high = analysis.red_flag_high_count;
    const med = analysis.red_flag_medium_count;
    const toneClass =
      high > 0
        ? "company-kpi-cell--danger"
        : med > 0
          ? "company-kpi-cell--warn"
          : "company-kpi-cell--safe";
    return (
      <div
        className={`company-kpi-cell company-kpi-cell--interactive ${toneClass}`}
        onClick={onClickRedFlags}
        role={onClickRedFlags ? "button" : undefined}
        tabIndex={onClickRedFlags ? 0 : undefined}
      >
        <div className="company-kpi-cell__label">
          <span>买方排雷灯</span>
          <RightOutlined style={{ fontSize: 10 }} />
        </div>
        <div className="company-kpi-cell__value">
          {high > 0 ? (
            <Tag color="error" style={{ marginInlineEnd: 0 }}>
              红线 {high} 高危{med > 0 ? ` · ${med} 关注` : ""}
            </Tag>
          ) : med > 0 ? (
            <Tag color="warning" style={{ marginInlineEnd: 0 }}>
              关注 {med} 项
            </Tag>
          ) : (
            <Tag color="success" style={{ marginInlineEnd: 0 }}>
              排雷通过
            </Tag>
          )}
        </div>
        <div className="company-kpi-cell__sub">
          已扫 {analysis.red_flags.length} 项 · 查看尽调清单
        </div>
      </div>
    );
  };

  if (isFinancial) {
    const pbVal = selfPeer?.pb ?? null;
    const peVal = selfPeer?.pe_ttm ?? null;
    const roeVal = selfPeer?.roe ?? latestDupont?.roe ?? null;
    const primaryPrem = peers.pb_premium_pct ?? peers.pe_premium_pct;
    const primaryPremLabel = peers.pb_premium_pct != null ? "PB 相对同行" : "PE 相对同行";

    return (
      <div className="company-ev-strip" data-testid="enterprise-value-strip" data-caliber="financial">
        <div className="company-kpi-cell">
          <div className="company-kpi-cell__label">
            <span>市净率 PB(LF)</span>
            <Tooltip title="银行与非银金融以净资产定价为核心，投行估值采用 PB-ROE 框架，不适用工业企业 EV / 净负债口径">
              <InfoCircleOutlined className="company-kpi-cell__tip" />
            </Tooltip>
          </div>
          <div className="company-kpi-cell__value num">{fmtMultiple(pbVal, 2)}</div>
          <div className="company-kpi-cell__sub">
            申万同行中位 <span className="num">{fmtMultiple(peers.median_pb, 2)}</span>
          </div>
        </div>

        <div className="company-kpi-cell">
          <div className="company-kpi-cell__label">
            <span>净资产收益率 ROE</span>
          </div>
          <div className="company-kpi-cell__value num">{fmtFixed(roeVal, 2, "%")}</div>
          <div className="company-kpi-cell__sub">
            申万同行中位 <span className="num">{fmtFixed(peers.median_roe, 1, "%")}</span>
          </div>
        </div>

        <div className="company-kpi-cell">
          <div className="company-kpi-cell__label">
            <span>市盈率 PE(TTM)</span>
          </div>
          <div className="company-kpi-cell__value num">{fmtMultiple(peVal, 1)}</div>
          <div className="company-kpi-cell__sub">
            申万同行中位 <span className="num">{fmtMultiple(peers.median_pe_ttm, 1)}</span>
          </div>
        </div>

        <div className="company-kpi-cell">
          <div className="company-kpi-cell__label">
            <span>股东总回报</span>
            <Tooltip title="股息率(TTM) + 近 12 个月回购收益率">
              <InfoCircleOutlined className="company-kpi-cell__tip" />
            </Tooltip>
          </div>
          <div className="company-kpi-cell__value num">{fmtFixed(shareholderYield, 2, "%")}</div>
          <div className="company-kpi-cell__sub">
            {ev.dv_ratio != null ? (
              <>股息率 <span className="num">{fmtFixed(ev.dv_ratio, 2, "%")}</span> · 金融口径</>
            ) : (
              "金融口径 · 豁免 EV"
            )}
          </div>
        </div>

        <div
          className="company-kpi-cell company-kpi-cell--interactive"
          onClick={onClickComps}
          role={onClickComps ? "button" : undefined}
          tabIndex={onClickComps ? 0 : undefined}
        >
          <div className="company-kpi-cell__label">
            <span>{primaryPremLabel}</span>
            <RightOutlined style={{ fontSize: 10 }} />
          </div>
          <div className="company-kpi-cell__value">
            {primaryPrem != null ? (
              <Tag color={primaryPrem <= 0 ? "success" : "error"} style={{ marginInlineEnd: 0 }}>
                {fmtSigned(primaryPrem, 1, "%")}
              </Tag>
            ) : (
              <span className="num">--</span>
            )}
          </div>
          <div className="company-kpi-cell__sub">
            {peers.pe_premium_pct != null && peers.pb_premium_pct != null ? (
              <>PE 溢折价 <span className="num">{fmtSigned(peers.pe_premium_pct, 1, "%")}</span></>
            ) : (
              `${peers.industry_name ?? "申万同行"} ${peers.peer_count} 家对比`
            )}
          </div>
        </div>

        {renderRedFlagCell()}
      </div>
    );
  }

  const cashCoverNote =
    ev.cash_to_short_debt == null
      ? "暂无短债披露"
      : ev.cash_to_short_debt >= 1.5
        ? "短债覆盖充裕"
        : ev.cash_to_short_debt < 1
          ? "短债覆盖偏紧"
          : "短债覆盖中性";

  return (
    <div className="company-ev-strip" data-testid="enterprise-value-strip" data-caliber="corporate">
      <div className="company-kpi-cell">
        <div className="company-kpi-cell__label">
          <span>企业价值 EV</span>
          <Tooltip title="EV = 总市值 + 有息负债 + 少数股东权益 - 货币资金">
            <InfoCircleOutlined className="company-kpi-cell__tip" />
          </Tooltip>
        </div>
        <div className="company-kpi-cell__value num">{fmtYi(ev.ev_yi, 1)}</div>
        <div className="company-kpi-cell__sub">市值 + 净负债 + 少数股东</div>
      </div>

      <div className="company-kpi-cell">
        <div className="company-kpi-cell__label">
          <span>净负债 Net Debt</span>
        </div>
        <div className="company-kpi-cell__value num">{fmtYi(ev.net_debt_yi, 1)}</div>
        <div className="company-kpi-cell__sub">
          {ev.net_debt_yi != null && ev.net_debt_yi < 0 ? "净现金结构" : "有息负债 - 货币资金"}
        </div>
      </div>

      <div className="company-kpi-cell">
        <div className="company-kpi-cell__label">
          <span>EV / EBIT</span>
        </div>
        <div className="company-kpi-cell__value num">{fmtMultiple(ev.ev_to_ebitda, 1)}</div>
        <div className="company-kpi-cell__sub">资本结构中性估值倍数</div>
      </div>

      <div className="company-kpi-cell">
        <div className="company-kpi-cell__label">
          <span>现金 / 短债</span>
        </div>
        <div className="company-kpi-cell__value num">{fmtRatioX(ev.cash_to_short_debt, 2)}</div>
        <div className="company-kpi-cell__sub">{cashCoverNote}</div>
      </div>

      <div
        className="company-kpi-cell company-kpi-cell--interactive"
        onClick={onClickComps}
        role={onClickComps ? "button" : undefined}
        tabIndex={onClickComps ? 0 : undefined}
      >
        <div className="company-kpi-cell__label">
          <span>PE 相对同行 · 回报</span>
          <RightOutlined style={{ fontSize: 10 }} />
        </div>
        <div className="company-kpi-cell__value" style={{ display: "flex", alignItems: "center", gap: 6 }}>
          {peers.pe_premium_pct != null ? (
            <Tag color={peers.pe_premium_pct <= 0 ? "success" : "error"} style={{ marginInlineEnd: 0 }}>
              {fmtSigned(peers.pe_premium_pct, 1, "%")}
            </Tag>
          ) : (
            <span className="num">--</span>
          )}
          {shareholderYield != null && (
            <span className="num" style={{ fontSize: 12, color: "var(--text-secondary)", fontWeight: 500 }}>
              回报 {fmtFixed(shareholderYield, 2, "%")}
            </span>
          )}
        </div>
        <div className="company-kpi-cell__sub">
          {peers.industry_name ? `${peers.industry_name} ${peers.peer_count} 家同行` : "点击进入 Comps 估值"}
        </div>
      </div>

      {renderRedFlagCell()}
    </div>
  );
}
