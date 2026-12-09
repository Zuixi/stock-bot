"""Pure investment-banking analytics engine: EV, DuPont, TTM/Standalone-Q, Red Flags, Comps."""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.schemas.company import (
    AuditOpinionItemOut,
    BusinessProfileOut,
    DupontPointOut,
    EarningsQualityOut,
    EnterpriseValueOut,
    PeerBenchmarksOut,
    PeerMetricOut,
    RedFlagItemOut,
    StatementBasis,
    StatementPeriodColOut,
    StatementRowOut,
)

_YI = 1e8
_WAN_TO_YI = 1e4  # TuShare total_mv / total_share is in 万元 / 万股 → /1e4 = 亿元 / 亿股
FINANCIAL_SW_L1 = frozenset({"银行", "非银金融"})


def is_financial_sector(sw_l1: str | None) -> bool:
    return bool(sw_l1 and sw_l1.strip() in FINANCIAL_SW_L1)


def count_screener_red_flags(
    *,
    is_financial: bool,
    ocf_to_net_profit: float | None,
    debt_to_asset: float | None,
    upcoming_float_90d_ratio: float | None,
    pledge_ratio_pct: float | None = None,
    has_non_std_audit: bool = False,
) -> tuple[int, int]:
    """Screener-level (high, medium) red-flag counts aligned with Phase 2 dossier rules."""
    high_cnt, med_cnt = 0, 0
    if not is_financial:
        if ocf_to_net_profit is not None and ocf_to_net_profit < 0.5:
            high_cnt += 1
        elif ocf_to_net_profit is not None and ocf_to_net_profit < 0.8:
            med_cnt += 1
        if debt_to_asset is not None and debt_to_asset > 75.0:
            high_cnt += 1
        elif debt_to_asset is not None and debt_to_asset > 65.0:
            med_cnt += 1
    uf = upcoming_float_90d_ratio or 0.0
    if uf >= 5.0:
        high_cnt += 1
    elif uf >= 1.5:
        med_cnt += 1
    if pledge_ratio_pct is not None:
        if pledge_ratio_pct >= 30.0:
            high_cnt += 1
        elif pledge_ratio_pct >= 15.0:
            med_cnt += 1
    if has_non_std_audit:
        high_cnt += 1
    return high_cnt, med_cnt


@dataclass(frozen=True)
class PeriodBundle:
    period: date
    report_type: str
    ann_date: date | None
    revision_count: int
    inc: dict[str, float | None]
    bal: dict[str, float | None]
    cf: dict[str, float | None]


def safe_div(num: float | None, den: float | None, *, scale: float = 1.0) -> float | None:
    if num is None or den is None or den == 0:
        return None
    return (num / den) * scale


def median_or_none(values: Sequence[float | None]) -> float | None:
    valid = [v for v in values if v is not None]
    return float(statistics.median(valid)) if valid else None


def quarter_of(d: date) -> int:
    if d.month <= 3:
        return 1
    if d.month <= 6:
        return 2
    if d.month <= 9:
        return 3
    return 4


def period_label(d: date, basis: StatementBasis) -> str:
    q = quarter_of(d)
    yr = d.year % 100
    if basis == "fy":
        return str(d.year)
    if basis == "ttm":
        return f"{yr:02d}Q{q} TTM"
    if basis == "q":
        return f"{yr:02d}Q{q}"
    return f"{yr:02d}Q{q}" if q < 4 else f"{d.year}FY"


def _add_opt(*vals: float | None) -> float | None:
    present = [v for v in vals if v is not None]
    return sum(present) if present else None


def _sub_opt(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return a - b


def _short_debt(bal: dict[str, float | None]) -> float | None:
    return _add_opt(bal.get("st_borrow"), bal.get("st_note_payable"))


def _long_debt(bal: dict[str, float | None]) -> float | None:
    return _add_opt(bal.get("lt_borrow"), bal.get("bond_payable"))


def _total_interest_debt(bal: dict[str, float | None]) -> float | None:
    return _add_opt(_short_debt(bal), _long_debt(bal))


def _minority_interest(bal: dict[str, float | None]) -> float | None:
    inc_m = bal.get("total_hldr_eqy_inc_min_int")
    exc_m = bal.get("total_hldr_eqy_exc_min_int")
    if inc_m is None or exc_m is None:
        return None
    return max(0.0, inc_m - exc_m)


def _approx_fcf(cf: dict[str, float | None]) -> float | None:
    ocf = cf.get("n_cashflow_act")
    icf = cf.get("n_cashflow_inv_act")
    if ocf is None or icf is None:
        return None
    return ocf + icf


def _flow_transform(
    bundles: list[PeriodBundle],
    attr: str,
    key: str,
    basis: StatementBasis,
) -> list[tuple[PeriodBundle, float | None]]:
    """Transform cumulative YTD flow items into standalone Q, TTM, FY, or raw YTD."""
    by_yq: dict[tuple[int, int], float | None] = {}
    for b in bundles:
        src = b.inc if attr == "inc" else b.cf
        val = _approx_fcf(src) if key == "approx_fcf" else src.get(key)
        by_yq[(b.period.year, quarter_of(b.period))] = val

    out: list[tuple[PeriodBundle, float | None]] = []
    for b in bundles:
        y, q = b.period.year, quarter_of(b.period)
        cur = by_yq.get((y, q))
        if basis == "fy":
            if q != 4:
                continue
            out.append((b, cur))
        elif basis == "ytd":
            out.append((b, cur))
        elif basis == "q":
            if q == 1:
                out.append((b, cur))
            else:
                prev = by_yq.get((y, q - 1))
                out.append((b, _sub_opt(cur, prev)))
        elif basis == "ttm":
            if q == 4:
                out.append((b, cur))
            else:
                prev_fy = by_yq.get((y - 1, 4))
                prev_same_q = by_yq.get((y - 1, q))
                if cur is not None and prev_fy is not None and prev_same_q is not None:
                    out.append((b, cur + prev_fy - prev_same_q))
                else:
                    out.append((b, None))
    return out


def compute_latest_ttm_flows(bundles: list[PeriodBundle]) -> dict[str, float | None]:
    """Compute latest TTM flow figures from chronologically sorted bundles."""
    if not bundles:
        return {}
    keys_inc = (
        "revenue",
        "operate_cost",
        "operate_profit",
        "n_income",
        "n_income_attr_p",
        "deduct_n_income",
        "rd_exp",
        "fin_exp",
        "basic_eps",
    )
    keys_cf = ("n_cashflow_act", "n_cashflow_inv_act", "c_recp_from_release_sale_sg", "approx_fcf")
    res: dict[str, float | None] = {}
    for k in keys_inc:
        pts = _flow_transform(bundles, "inc", k, "ttm")
        res[k] = pts[-1][1] if pts else None
        if res[k] is None:
            # Fallback to latest cumulative if TTM history < 1y
            res[k] = bundles[-1].inc.get(k)
    for k in keys_cf:
        pts = _flow_transform(bundles, "cf", k, "ttm")
        res[k] = pts[-1][1] if pts else None
        if res[k] is None:
            res[k] = _approx_fcf(bundles[-1].cf) if k == "approx_fcf" else bundles[-1].cf.get(k)
    return res


def compute_enterprise_value(
    *,
    total_mv_wan: float | None,
    total_share_wan: float | None,
    float_share_wan: float | None,
    free_share_wan: float | None,
    dv_ratio: float | None,
    buyback_12m_yuan: float | None,
    latest_bal: dict[str, float | None],
    ttm_flows: dict[str, float | None],
) -> EnterpriseValueOut:
    mcap_yi = total_mv_wan / _WAN_TO_YI if total_mv_wan is not None else None
    cash = latest_bal.get("money_cap")
    sdebt = _short_debt(latest_bal)
    ldebt = _long_debt(latest_bal)
    idebt = _total_interest_debt(latest_bal)
    minority = _minority_interest(latest_bal)
    ta = latest_bal.get("total_assets")

    cash_yi = cash / _YI if cash is not None else None
    sdebt_yi = sdebt / _YI if sdebt is not None else None
    ldebt_yi = ldebt / _YI if ldebt is not None else None
    idebt_yi = idebt / _YI if idebt is not None else None
    min_yi = minority / _YI if minority is not None else None
    net_debt_yi = (
        (idebt_yi or 0.0) - (cash_yi or 0.0)
        if (idebt_yi is not None or cash_yi is not None)
        else None
    )
    ev_yi = (
        mcap_yi + (idebt_yi or 0.0) + (min_yi or 0.0) - (cash_yi or 0.0)
        if mcap_yi is not None
        else None
    )

    # Approximate EBIT = operate_profit + max(fin_exp, 0) as proxy denominator for EV/EBIT
    op = ttm_flows.get("operate_profit")
    fin = ttm_flows.get("fin_exp") or 0.0
    ebit_yi = (op + max(fin, 0.0)) / _YI if op is not None else None
    ev_to_ebitda = (
        ev_yi / ebit_yi if (ev_yi is not None and ebit_yi is not None and ebit_yi > 0) else None
    )

    buyback_yi = buyback_12m_yuan / _YI if buyback_12m_yuan is not None else None
    buyback_yield = (
        (buyback_yi / mcap_yi) * 100.0
        if (buyback_yi is not None and mcap_yi is not None and mcap_yi > 0)
        else None
    )
    total_yield = (
        (dv_ratio or 0.0) + (buyback_yield or 0.0)
        if (dv_ratio is not None or buyback_yield is not None)
        else None
    )

    return EnterpriseValueOut(
        market_cap_yi=round(mcap_yi, 2) if mcap_yi is not None else None,
        cash_yi=round(cash_yi, 2) if cash_yi is not None else None,
        short_debt_yi=round(sdebt_yi, 2) if sdebt_yi is not None else None,
        long_debt_yi=round(ldebt_yi, 2) if ldebt_yi is not None else None,
        interest_debt_yi=round(idebt_yi, 2) if idebt_yi is not None else None,
        minority_interest_yi=round(min_yi, 2) if min_yi is not None else None,
        net_debt_yi=round(net_debt_yi, 2) if net_debt_yi is not None else None,
        ev_yi=round(ev_yi, 2) if ev_yi is not None else None,
        ev_to_ebitda=round(ev_to_ebitda, 2) if ev_to_ebitda is not None else None,
        cash_to_short_debt=round(v, 2) if (v := safe_div(cash, sdebt)) is not None else None,
        interest_debt_ratio=(
            round(v, 2) if (v := safe_div(idebt, ta, scale=100.0)) is not None else None
        ),
        free_float_pct=(
            round(v, 2)
            if (v := safe_div(free_share_wan, total_share_wan, scale=100.0)) is not None
            else None
        ),
        total_share_yi=round(total_share_wan / _WAN_TO_YI, 2) if total_share_wan else None,
        float_share_yi=round(float_share_wan / _WAN_TO_YI, 2) if float_share_wan else None,
        free_share_yi=round(free_share_wan / _WAN_TO_YI, 2) if free_share_wan else None,
        dv_ratio=round(dv_ratio, 2) if dv_ratio is not None else None,
        buyback_12m_yi=round(buyback_yi, 2) if buyback_yi is not None else None,
        buyback_yield_pct=round(buyback_yield, 2) if buyback_yield is not None else None,
        total_shareholder_yield_pct=round(total_yield, 2) if total_yield is not None else None,
    )


def compute_dupont(bundles: list[PeriodBundle]) -> list[DupontPointOut]:
    """Compute annual DuPont 3-factor decomposition plus latest TTM row."""
    if not bundles:
        return []
    fy_bundles = [b for b in bundles if quarter_of(b.period) == 4][-4:]
    points: list[DupontPointOut] = []
    for b in fy_bundles:
        rev = b.inc.get("revenue")
        np = b.inc.get("n_income_attr_p") or b.inc.get("n_income")
        ta = b.bal.get("total_assets")
        eq = b.bal.get("total_hldr_eqy_exc_min_int") or b.bal.get("total_hldr_eqy_inc_min_int")
        nm = safe_div(np, rev, scale=100.0)
        at = safe_div(rev, ta)
        em = safe_div(ta, eq)
        roe = safe_div(np, eq, scale=100.0)
        points.append(
            DupontPointOut(
                period=str(b.period.year),
                roe=round(roe, 2) if roe is not None else None,
                net_margin=round(nm, 2) if nm is not None else None,
                asset_turnover=round(at, 2) if at is not None else None,
                equity_multiplier=round(em, 2) if em is not None else None,
            )
        )

    latest = bundles[-1]
    if quarter_of(latest.period) != 4:
        ttm = compute_latest_ttm_flows(bundles)
        rev = ttm.get("revenue")
        np = ttm.get("n_income_attr_p") or ttm.get("n_income")
        ta = latest.bal.get("total_assets")
        eq = latest.bal.get("total_hldr_eqy_exc_min_int") or latest.bal.get(
            "total_hldr_eqy_inc_min_int"
        )
        nm = safe_div(np, rev, scale=100.0)
        at = safe_div(rev, ta)
        em = safe_div(ta, eq)
        roe = safe_div(np, eq, scale=100.0)
        points.append(
            DupontPointOut(
                period="TTM",
                roe=round(roe, 2) if roe is not None else None,
                net_margin=round(nm, 2) if nm is not None else None,
                asset_turnover=round(at, 2) if at is not None else None,
                equity_multiplier=round(em, 2) if em is not None else None,
            )
        )
    return points


def compute_earnings_quality(
    bundles: list[PeriodBundle], ttm_flows: dict[str, float | None]
) -> EarningsQualityOut:
    if not bundles:
        return EarningsQualityOut()
    latest = bundles[-1]
    rev = ttm_flows.get("revenue")
    np = ttm_flows.get("n_income_attr_p") or ttm_flows.get("n_income")
    deduct = ttm_flows.get("deduct_n_income")
    ocf = ttm_flows.get("n_cashflow_act")
    sale_cash = ttm_flows.get("c_recp_from_release_sale_sg")
    fcf = ttm_flows.get("approx_fcf")

    ocf_to_np = safe_div(ocf, np) if (np is not None and np > 0) else None
    cash_to_rev = safe_div(sale_cash, rev)
    deduct_to_np = safe_div(deduct, np, scale=100.0) if (np is not None and np > 0) else None
    return EarningsQualityOut(
        period=latest.period.isoformat(),
        ocf_to_net_profit=round(ocf_to_np, 2) if ocf_to_np is not None else None,
        cash_to_revenue=round(cash_to_rev, 2) if cash_to_rev is not None else None,
        deduct_to_net_profit=round(deduct_to_np, 1) if deduct_to_np is not None else None,
        ocf_yi=round(ocf / _YI, 2) if ocf is not None else None,
        approx_fcf_yi=round(fcf / _YI, 2) if fcf is not None else None,
        n_income_attr_p_yi=round(np / _YI, 2) if np is not None else None,
        deduct_n_income_yi=round(deduct / _YI, 2) if deduct is not None else None,
    )


def compute_business_profile(
    bundles: list[PeriodBundle], ttm_flows: dict[str, float | None]
) -> BusinessProfileOut:
    if not bundles:
        return BusinessProfileOut()
    latest = bundles[-1]
    ta = latest.bal.get("total_assets")
    rev = ttm_flows.get("revenue")
    ocf = ttm_flows.get("n_cashflow_act")
    icf = ttm_flows.get("n_cashflow_inv_act")
    capex_proxy = abs(icf) if (icf is not None and icf < 0) else None

    return BusinessProfileOut(
        period=latest.period.isoformat(),
        fix_asset_ratio=(
            round(v, 1)
            if (v := safe_div(latest.bal.get("fix_assets"), ta, scale=100.0)) is not None
            else None
        ),
        intan_asset_ratio=(
            round(v, 1)
            if (v := safe_div(latest.bal.get("intan_assets"), ta, scale=100.0)) is not None
            else None
        ),
        ar_to_revenue=(
            round(v, 1)
            if (v := safe_div(latest.bal.get("accounts_receiv"), rev, scale=100.0)) is not None
            else None
        ),
        inv_to_revenue=(
            round(v, 1)
            if (v := safe_div(latest.bal.get("inventories"), rev, scale=100.0)) is not None
            else None
        ),
        rd_to_revenue=(
            round(v, 2)
            if (v := safe_div(ttm_flows.get("rd_exp"), rev, scale=100.0)) is not None
            else None
        ),
        capex_to_ocf=(
            round(v, 2)
            if (ocf is not None and ocf > 0 and (v := safe_div(capex_proxy, ocf)) is not None)
            else None
        ),
    )


def evaluate_red_flags(
    *,
    ev: EnterpriseValueOut,
    eq: EarningsQualityOut,
    latest_bal: dict[str, float | None],
    revision_periods: list[date],
    upcoming_floats_90d_ratio: float | None,
    block_trade_90d_discount_pct: float | None,
    block_trade_90d_amount_yi: float | None,
    is_financial: bool = False,
    pledge_ratio_pct: float | None = None,
    audits: Sequence[AuditOpinionItemOut] = (),
    goodwill_yi: float | None = None,
) -> list[RedFlagItemOut]:
    """Evaluate forensic accounting & trading microstructure red flags."""
    flags: list[RedFlagItemOut] = []

    if is_financial:
        flags.append(
            RedFlagItemOut(
                key="financial_sector_caliber",
                group="财务法务",
                level="pass",
                title="金融业特殊会计口径",
                value_text="适用金融监管口径",
                threshold_text="豁免工业负债/存贷双高红线",
                detail=(
                    "银行与非银金融企业的客户存款/准备金天然计入负债且经营现金流受存贷摆布，"
                    "工业企业负债率、现金短债比与存贷双高指标不适用"
                ),
                source="sw_industry_classes: 银行 / 非银金融",
            )
        )
    else:
        # 1. Short-term debt coverage (cash / short-term interest-bearing debt)
        csd = ev.cash_to_short_debt
        if csd is not None:
            lvl = "high" if csd < 0.8 else "medium" if csd < 1.0 else "pass"
            flags.append(
                RedFlagItemOut(
                    key="cash_short_debt",
                    group="财务法务",
                    level=lvl,
                    title="短期有息债覆盖度",
                    value_text=f"现金短债比 {csd:.2f}×",
                    threshold_text="安全线 ≥ 1.00×",
                    detail=(
                        f"货币资金 {ev.cash_yi or 0:.1f} 亿 vs "
                        f"短期有息债 {ev.short_debt_yi or 0:.1f} 亿"
                        + ("，短债偿付承压" if lvl != "pass" else "，流动性充裕")
                    ),
                    source="balance_sheet_facts: money_cap / (st_borrow + st_note_payable)",
                )
            )

        # 2. High cash + high debt ("存贷双高")
        ta = latest_bal.get("total_assets")
        cash_ratio = safe_div(latest_bal.get("money_cap"), ta, scale=100.0)
        idebt_ratio = ev.interest_debt_ratio
        if cash_ratio is not None and idebt_ratio is not None:
            is_double_high = cash_ratio >= 18.0 and idebt_ratio >= 30.0
            flags.append(
                RedFlagItemOut(
                    key="cash_debt_double_high",
                    group="财务法务",
                    level="high" if is_double_high else "pass",
                    title="存贷双高风险扫描",
                    value_text=f"现金占比 {cash_ratio:.1f}% / 有息债 {idebt_ratio:.1f}%",
                    threshold_text="警戒线：现金≥18% 且 有息债≥30%",
                    detail=(
                        "账面货币资金与有息负债同时偏高，需核查受限资金比例与财务利息收入匹配度"
                        if is_double_high
                        else "货币资金与有息负债结构未触发存贷双高警戒"
                    ),
                    source="balance_sheet_facts: money_cap & interest_debt / total_assets",
                )
            )

        # 3. Earnings cash conversion (OCF / Net Profit)
        ocf_np = eq.ocf_to_net_profit
        if ocf_np is not None:
            lvl = "high" if ocf_np < 0.5 else "medium" if ocf_np < 0.8 else "pass"
            flags.append(
                RedFlagItemOut(
                    key="ocf_to_net_profit",
                    group="财务法务",
                    level=lvl,
                    title="盈利现金含金量（净现比）",
                    value_text=f"{ocf_np:.2f}×",
                    threshold_text="健康线 ≥ 0.80×",
                    detail=(
                        "经营现金流显著落后于账面利润，需警惕应收/存货膨胀或纸面利润"
                        if lvl != "pass"
                        else "经营现金流有效覆盖净利润，盈利质量扎实"
                    ),
                    source="cash_flow_statement_facts: n_cashflow_act / n_income_attr_p",
                )
            )

        # 4. Sales cash ratio (c_recp_from_release_sale_sg / revenue)
        cr = eq.cash_to_revenue
        if cr is not None:
            lvl = "high" if cr < 0.8 else "medium" if cr < 0.9 else "pass"
            flags.append(
                RedFlagItemOut(
                    key="cash_to_revenue",
                    group="财务法务",
                    level=lvl,
                    title="营收收现比",
                    value_text=f"{cr:.2f}×",
                    threshold_text="健康线 ≥ 0.90×",
                    detail=(
                        "销售回款率偏低，可能存在放宽账期冲营收或下游回款恶化"
                        if lvl != "pass"
                        else "销售商品收现与营业收入高度匹配"
                    ),
                    source="cash_flow_statement_facts: c_recp_from_release_sale_sg / revenue",
                )
            )

    if eq.n_income_attr_p_yi is not None and eq.n_income_attr_p_yi < 0:
        flags.append(
            RedFlagItemOut(
                key="negative_net_profit",
                group="财务法务",
                level="high",
                title="滚动归母净利润为负",
                value_text=f"{eq.n_income_attr_p_yi:.2f} 亿元",
                threshold_text="红线 < 0",
                detail="TTM 归母净利润录得亏损，PE 估值指标失效，建议切至 PB / EV 维度评估",
                source="income_statement_facts: n_income_attr_p (TTM)",
            )
        )

    # 5. Deducted net profit ratio (扣非/归母)
    dn = eq.deduct_to_net_profit
    if dn is not None:
        lvl = "high" if dn < 50.0 else "medium" if dn < 70.0 else "pass"
        flags.append(
            RedFlagItemOut(
                key="deduct_ratio",
                group="财务法务",
                level=lvl,
                title="扣非净利润占比",
                value_text=f"{dn:.1f}%",
                threshold_text="主业线 ≥ 70%",
                detail=(
                    "非经常性损益（补助/资产处置等）对净利润贡献过高，主业盈利偏弱"
                    if lvl != "pass"
                    else "主业扣非利润占比高，盈利可持续性较好"
                ),
                source="income_statement_facts: deduct_n_income / n_income_attr_p",
            )
        )

    # 6. Historical financial restatements / revisions
    rev_cnt = len(revision_periods)
    flags.append(
        RedFlagItemOut(
            key="report_revisions",
            group="财务法务",
            level="medium" if rev_cnt > 0 else "pass",
            title="财报历史修订追踪",
            value_text=f"近20期修订 {rev_cnt} 次" if rev_cnt else "无历史修订记录",
            threshold_text="修订即提示复核",
            detail=(
                f"涉及报告期：{', '.join(d.isoformat() for d in revision_periods[:3])}"
                "，请在财务表核查版本差异"
                if rev_cnt
                else "最近财报版本一致，未发现重述或口径修订"
            ),
            source="financial_report_revisions",
        )
    )

    # 7. Upcoming 90-day share float unlocks
    uf = upcoming_floats_90d_ratio or 0.0
    ulvl = "high" if uf >= 5.0 else "medium" if uf >= 1.5 else "pass"
    flags.append(
        RedFlagItemOut(
            key="upcoming_floats_90d",
            group="交易治理",
            level=ulvl,
            title="未来 90 天限售解禁压力",
            value_text=f"占总股本 {uf:.2f}%",
            threshold_text="高危线 ≥ 5.0%",
            detail=(
                "近期存在较大规模限售股解禁，需防范供给冲击与股东减持"
                if ulvl != "pass"
                else "未来 90 天无限售股大额解禁压力"
            ),
            source="share_floats (next 90d)",
        )
    )

    # 8. Block trade 90d discount
    if block_trade_90d_discount_pct is not None and (block_trade_90d_amount_yi or 0) > 0:
        blvl = (
            "high"
            if block_trade_90d_discount_pct <= -8.0
            else "medium"
            if block_trade_90d_discount_pct <= -5.0
            else "pass"
        )
        flags.append(
            RedFlagItemOut(
                key="block_trade_discount",
                group="交易治理",
                level=blvl,
                title="近 90 日大宗交易折溢价",
                value_text=(
                    f"{block_trade_90d_amount_yi:.2f}亿 · "
                    f"均折价 {block_trade_90d_discount_pct:+.1f}%"
                ),
                threshold_text="警戒线 ≤ -5.0%",
                detail=(
                    "大宗交易大幅折价成交，可能伴随股东借道减持与短期筹码抛压"
                    if blvl != "pass"
                    else "近期大宗交易折溢价处于正常区间"
                ),
                source="block_trades (90d vs close)",
            )
        )

    # 9. Equity pledge ratio (Phase 2: pledge_stat)
    if pledge_ratio_pct is not None:
        plvl = (
            "high" if pledge_ratio_pct >= 30.0 else "medium" if pledge_ratio_pct >= 15.0 else "pass"
        )
        flags.append(
            RedFlagItemOut(
                key="equity_pledge",
                group="交易治理",
                level=plvl,
                title="股权质押比例",
                value_text=f"{pledge_ratio_pct:.2f}%",
                threshold_text="警戒 ≥ 15% · 高危 ≥ 30%",
                detail=(
                    "总股本质押比例偏高，股价大幅波动时存在强平或控制权转移风险"
                    if plvl != "pass"
                    else "公司股权质押比例处于较低安全区间"
                ),
                source="company_pledge_stats (TuShare pledge_stat)",
            )
        )

    # 10. Financial audit opinion (Phase 2: fina_audit)
    if audits:
        recent_3 = list(audits[:3])
        non_std = [a for a in recent_3 if "标准无保留" not in a.audit_result]
        agency_changed = (
            len(recent_3) >= 2
            and recent_3[0].audit_agency
            and recent_3[1].audit_agency
            and recent_3[0].audit_agency != recent_3[1].audit_agency
        )
        alvl = "high" if non_std else "medium" if agency_changed else "pass"
        latest_a = recent_3[0]
        flags.append(
            RedFlagItemOut(
                key="audit_opinion",
                group="财务法务",
                level=alvl,
                title="财务审计意见与事务所变更",
                value_text=latest_a.audit_result,
                threshold_text="非标准无保留即高危 · 换所提示复核",
                detail=(
                    f"近 3 期存在非标审计意见（{non_std[0].end_date.isoformat()}："
                    f"{non_std[0].audit_result}）"
                    if non_std
                    else (
                        f"最新年度审计机构由「{recent_3[1].audit_agency}」变更为"
                        f"「{latest_a.audit_agency}」，建议核查换所原因"
                        if agency_changed
                        else f"连续标准无保留意见（审计机构：{latest_a.audit_agency or '--'}）"
                    )
                ),
                source="company_audit_opinions (TuShare fina_audit)",
            )
        )

    # 11. Goodwill impairment risk (Phase 2: balancesheet goodwill)
    if goodwill_yi is not None and not is_financial:
        eq_raw = latest_bal.get("total_hldr_eqy_exc_min_int") or latest_bal.get(
            "total_hldr_eqy_inc_min_int"
        )
        eq_yi = eq_raw / _YI if eq_raw is not None else None
        if eq_yi is not None and eq_yi > 0:
            gw_pct = (goodwill_yi / eq_yi) * 100.0
            glvl = "high" if gw_pct >= 30.0 else "medium" if gw_pct >= 15.0 else "pass"
            flags.append(
                RedFlagItemOut(
                    key="goodwill_ratio",
                    group="财务法务",
                    level=glvl,
                    title="商誉占归母净资产比",
                    value_text=f"{gw_pct:.1f}%（商誉 {goodwill_yi:.2f}亿）",
                    threshold_text="警戒 ≥ 15% · 高危 ≥ 30%",
                    detail=(
                        "商誉占净资产比重较高，若并购标的业绩不及预期将面临大额减值冲击"
                        if glvl != "pass"
                        else "账面商誉规模可控，减值拖累风险较低"
                    ),
                    source="company_dossier_sync_state: goodwill / equity",
                )
            )

    order = {"high": 0, "medium": 1, "pass": 2}
    flags.sort(key=lambda item: order[item.level])
    return flags


def build_peer_benchmarks(
    *,
    industry_code: str | None,
    industry_name: str | None,
    peers: list[PeerMetricOut],
) -> PeerBenchmarksOut:
    others = [p for p in peers if not p.is_self]
    self_row = next((p for p in peers if p.is_self), None)

    med_pe = median_or_none([p.pe_ttm for p in others if p.pe_ttm is not None and p.pe_ttm > 0])
    med_pb = median_or_none([p.pb for p in others if p.pb is not None and p.pb > 0])
    med_roe = median_or_none([p.roe for p in others])
    med_gm = median_or_none([p.gross_margin for p in others])
    med_nm = median_or_none([p.net_margin for p in others])
    med_rev = median_or_none([p.revenue_yoy for p in others])
    med_prof = median_or_none([p.profit_yoy for p in others])

    pe_prem = (
        round(((self_row.pe_ttm / med_pe) - 1.0) * 100.0, 1)
        if (self_row and self_row.pe_ttm and self_row.pe_ttm > 0 and med_pe and med_pe > 0)
        else None
    )
    pb_prem = (
        round(((self_row.pb / med_pb) - 1.0) * 100.0, 1)
        if (self_row and self_row.pb and self_row.pb > 0 and med_pb and med_pb > 0)
        else None
    )

    return PeerBenchmarksOut(
        industry_code=industry_code,
        industry_name=industry_name,
        peer_count=len(others),
        median_pe_ttm=round(med_pe, 2) if med_pe is not None else None,
        median_pb=round(med_pb, 2) if med_pb is not None else None,
        median_roe=round(med_roe, 2) if med_roe is not None else None,
        median_gross_margin=round(med_gm, 2) if med_gm is not None else None,
        median_net_margin=round(med_nm, 2) if med_nm is not None else None,
        median_revenue_yoy=round(med_rev, 2) if med_rev is not None else None,
        median_profit_yoy=round(med_prof, 2) if med_prof is not None else None,
        pe_premium_pct=pe_prem,
        pb_premium_pct=pb_prem,
        peers=peers,
    )


_INCOME_ROWS: list[tuple[str, str, bool, bool, bool]] = [
    ("revenue", "营业收入", True, True, True),
    ("operate_cost", "营业成本", True, False, False),
    ("operate_profit", "营业利润", True, True, False),
    ("total_profit", "利润总额", True, False, False),
    ("n_income", "净利润", True, False, False),
    ("n_income_attr_p", "归母净利润", True, True, False),
    ("deduct_n_income", "扣非归母净利润", True, True, False),
    ("sell_exp", "销售费用", True, False, False),
    ("admin_exp", "管理费用", True, False, False),
    ("rd_exp", "研发费用", True, False, False),
    ("fin_exp", "财务费用", True, False, False),
    ("basic_eps", "基本每股收益(元)", False, False, False),
]

_BALANCE_ROWS: list[tuple[str, str, bool, bool, bool]] = [
    ("total_assets", "总资产", True, True, True),
    ("total_liab", "总负债", True, False, False),
    ("total_hldr_eqy_exc_min_int", "归母净资产", True, True, False),
    ("money_cap", "货币资金", True, False, False),
    ("accounts_receiv", "应收账款", True, False, False),
    ("inventories", "存货", True, False, False),
    ("fix_assets", "固定资产", True, False, False),
    ("intan_assets", "无形资产", True, False, False),
    ("st_borrow", "短期借款", True, False, False),
    ("st_note_payable", "应付票据", True, False, False),
    ("lt_borrow", "长期借款", True, False, False),
    ("bond_payable", "应付债券", True, False, False),
]

_CASHFLOW_ROWS: list[tuple[str, str, bool, bool, bool]] = [
    ("c_recp_from_release_sale_sg", "销售商品收到的现金", True, False, True),
    ("n_cashflow_act", "经营活动现金流净额 (OCF)", True, True, False),
    ("n_cashflow_inv_act", "投资活动现金流净额", True, False, False),
    ("approx_fcf", "近似自由现金流 (OCF+ICF)", True, True, False),
    ("n_cashflow_fin_act", "筹资活动现金流净额", True, False, False),
    ("c_cash_equ_end_period", "期末现金及等价物", True, False, False),
]


def build_statement_matrix(
    bundles: list[PeriodBundle],
    basis: StatementBasis,
    period_count: int,
) -> tuple[
    list[StatementPeriodColOut], list[StatementRowOut], list[StatementRowOut], list[StatementRowOut]
]:
    """Build multi-basis (q/ttm/fy/ytd) financial statement tables in 亿元."""
    if not bundles:
        return [], [], [], []

    # Determine target periods based on basis
    selected_bundles = (
        [b for b in bundles if quarter_of(b.period) == 4] if basis == "fy" else list(bundles)
    )
    selected_bundles = selected_bundles[-period_count:]
    selected_dates = {b.period for b in selected_bundles}

    cols = [
        StatementPeriodColOut(
            period=b.period,
            label=period_label(b.period, basis),
            report_type=b.report_type,
            ann_date=b.ann_date,
            revision_count=b.revision_count,
        )
        for b in selected_bundles
    ]

    def _scale(v: float | None, is_money: bool) -> float | None:
        if v is None:
            return None
        return round(v / _YI, 2) if is_money else round(v, 4)

    def _build_flow_rows(
        attr: str, defs: list[tuple[str, str, bool, bool, bool]]
    ) -> list[StatementRowOut]:
        rows: list[StatementRowOut] = []
        for key, label, is_money, is_bold, is_base in defs:
            transformed = _flow_transform(bundles, attr, key, basis)
            by_date = {b.period: val for b, val in transformed if b.period in selected_dates}
            vals = [_scale(by_date.get(b.period), is_money) for b in selected_bundles]
            rows.append(
                StatementRowOut(
                    key=key,
                    label=label,
                    is_money=is_money,
                    is_bold=is_bold,
                    is_common_base=is_base,
                    values=vals,
                )
            )
        return rows

    def _build_balance_rows() -> list[StatementRowOut]:
        rows: list[StatementRowOut] = []
        for key, label, is_money, is_bold, is_base in _BALANCE_ROWS:
            vals = [_scale(b.bal.get(key), is_money) for b in selected_bundles]
            rows.append(
                StatementRowOut(
                    key=key,
                    label=label,
                    is_money=is_money,
                    is_bold=is_bold,
                    is_common_base=is_base,
                    values=vals,
                )
            )
        return rows

    return (
        cols,
        _build_flow_rows("inc", _INCOME_ROWS),
        _build_balance_rows(),
        _build_flow_rows("cf", _CASHFLOW_ROWS),
    )


def extract_row_dict(obj: Any, cols: tuple[str, ...]) -> dict[str, float | None]:
    if obj is None:
        return {}
    out: dict[str, float | None] = {}
    for c in cols:
        v = getattr(obj, c, None)
        out[c] = float(v) if v is not None else None
    return out
