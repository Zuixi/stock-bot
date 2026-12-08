"""自选体检的 10 个事实型探测器（纯函数，无 IO；只陈述已发生的事实，不做预测）。"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any

from app.services import regulatory_anomaly as ra

SEVERITIES: tuple[str, ...] = ("risk", "event", "attention", "background")
SEVERITY_RANK: dict[str, int] = {s: i for i, s in enumerate(SEVERITIES)}
MIN_HISTORY_DAYS = 60


@dataclass(frozen=True)
class TurnoverRow:
    trade_date: date
    turnover_rate: float


@dataclass(frozen=True)
class Fact:
    label: str
    value: float | str
    unit: str = ""


@dataclass(frozen=True)
class DetectorSpec:
    key: str
    label: str
    severity: str
    thresholds: dict[str, float]
    required_fields: tuple[str, ...]
    verify: str
    version: str
    rule_text: str
    definition: str
    source_tables: tuple[str, ...]
    update_note: str
    failure_modes: tuple[str, ...]


@dataclass(frozen=True)
class QuoteRow:
    trade_date: date
    close: float
    pre_close: float
    amount: float


@dataclass(frozen=True)
class LimitRow:
    up_limit: float
    high: float
    close: float
    pre_close: float = 0.0


@dataclass(frozen=True)
class AnnRow:
    announcement_id: str
    title: str
    category: str
    announcement_time: datetime | None


@dataclass(frozen=True)
class DtRow:
    trade_date: date
    net_amount: float


@dataclass(frozen=True)
class UnlockRow:
    float_date: date
    float_share: float | None = None
    float_ratio: float | None = None


@dataclass
class TriageContext:
    as_of: date
    names: dict[str, str] = field(default_factory=dict)
    symbols_order: list[str] = field(default_factory=list)
    quotes: dict[str, list[QuoteRow]] = field(default_factory=dict)
    limits: dict[str, LimitRow] = field(default_factory=dict)
    announcements: dict[str, list[AnnRow]] = field(default_factory=dict)
    dragon_tiger: dict[str, list[DtRow]] = field(default_factory=dict)
    unlocks: dict[str, list[UnlockRow]] = field(default_factory=dict)
    sector_pct: dict[str, float] = field(default_factory=dict)
    sector_rank: dict[str, float] = field(default_factory=dict)
    sector_of: dict[str, str] = field(default_factory=dict)
    sector_name: dict[str, str] = field(default_factory=dict)
    boards: dict[str, str] = field(default_factory=dict)
    exchanges: dict[str, str] = field(default_factory=dict)
    turnover: dict[str, list[TurnoverRow]] = field(default_factory=dict)
    index_pct: dict[str, dict[date, float]] = field(default_factory=dict)
    unavailable: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class TriageItem:
    symbol: str
    name: str
    detector: str
    severity: str
    headline: str
    facts: tuple[Fact, ...]
    as_of: date
    source: str
    verify: str
    rule_text: str = ""
    rule_version: str = ""
    source_table: str = ""
    day_pct: float | None = None


def _pct(close: float, base: float) -> float:
    return (close / base - 1.0) * 100.0 if base else 0.0


def _name(ctx: TriageContext, sym: str) -> str:
    return ctx.names.get(sym) or sym


def _hit(
    spec: DetectorSpec,
    ctx: TriageContext,
    sym: str,
    hl: str,
    facts: Iterable[Fact],
    src: str = "daily_quotes",
    **kw: Any,
) -> TriageItem:
    sev = kw.pop("sev", None) or spec.severity
    return TriageItem(
        sym, _name(ctx, sym), spec.key, sev, hl, tuple(facts), ctx.as_of, src, spec.verify, **kw
    )


_F = Fact
_VERIFY_OVR = {
    "new_announcement": "announcement",
    "dragon_tiger": "dragon_tiger",
    "sector_move": "sector",
}
_SPEC_META: tuple[tuple[str, str, str, dict[str, float]], ...] = (
    ("break_ma20", "跌破 20 日线", "risk", {"ma_days": 20}),
    ("drop_sharp", "跌得急", "risk", {"day_pct": -7.0, "five_day_pct": -12.0}),
    ("limit_up_state", "涨停 / 炸板", "risk", {"touch_tolerance": 0.005}),
    ("new_announcement", "有新公告", "event", {"days": 3}),
    ("dragon_tiger", "上了龙虎榜", "event", {"days": 3}),
    (
        "volume_spike",
        "放量异动",
        "attention",
        {"amount_ratio": 2.0, "abs_pct": 5.0, "avg_days": 20},
    ),
    ("new_high_low", "创 60 日新高 / 新低", "risk", {"days": 60}),
    ("sector_move", "所属板块在动", "background", {"top_ratio": 0.1, "min_abs_pct": 2.0}),
    ("unlock_soon", "30 天内解禁", "risk", {"days": 30, "min_ratio": 1.0, "risk_ratio": 3.0}),
    ("regulatory_anomaly", "监管异动", "risk", {"window_days": 3, "near_ratio": 0.8}),
)
_SPEC_FIELDS: dict[str, str] = {
    "break_ma20": "daily_quotes.close",
    "drop_sharp": "daily_quotes.close daily_quotes.pre_close",
    "limit_up_state": "stock_price_limits.up_limit daily_quotes.high daily_quotes.close",
    "new_announcement": "announcements.title announcements.announce_time",
    "dragon_tiger": "dragon_tiger_entries.net_amount dragon_tiger_entries.trade_date",
    "volume_spike": "daily_quotes.amount",
    "new_high_low": "daily_quotes.close",
    "sector_move": "sw_industry_members.symbol daily_quotes.close daily_quotes.pre_close",
    "unlock_soon": "share_floats.float_date share_floats.float_share share_floats.float_ratio",
    "regulatory_anomaly": (
        "daily_quotes.close daily_quotes.pre_close "
        "index_dailies.close daily_basic_indicators.turnover_rate"
    ),
}
# key|rule_text|definition|update_note|mode1;mode2;mode3
_SPEC_DOC = """
break_ma20|今日收盘跌破20日线且昨日在其上|判首次跌破MA20不重复报|盘后日线入库|停牌沿用前日;未复权跳变;次新不足21日不判
drop_sharp|当日跌幅≥7%或5日跌幅≥12%|陈述已发生跌幅是否越线|盘后日线入库|未复权除权失真;复牌可能补跌;次新不足6日不判
limit_up_state|收盘≥涨停价−0.005为涨停否则触板为炸板|按交易所涨停价陈述封板或炸板|盘后入库|ST/次新缺up_limit;一字板无成交;停牌不报
new_announcement|近3自然日有公告且权益变动优先|只陈述近三日公告事实|公告入库后算|盘后周末顺延;分类缺失退化普通;补充公告重复计入
dragon_tiger|近3交易日上龙虎榜展示次数与净额|陈述近三日上龙虎榜事实|龙虎榜盘后算|仅前五席位净额;同日多原因叠加;未上榜未达标准
volume_spike|成交额≥前20日均额2倍且涨跌幅≥5%|按成交额倍数描述放量价动|盘后成交额算|复牌积压易触线;一字板量低不触;次新或均额0不判
new_high_low|收盘>前60日最高新高或<最低新低|与近60日区间比较高低|盘后日线入库|次新不足60日不判;未复权除权误报;一字板无成交
sector_move|所属申万一级涨跌幅进前10%且≥2%|按申万一级均值分位陈述变动|盘后快照聚合|成分非PIT;大面积停牌均值失真;次新归属缺失不判
unlock_soon|未来30自然日解禁占总股本≥1%(≥3%risk)|陈述未来30天解禁规模|解禁计划入库|当天不报无记录非无解禁;缺ratio不判;分母总股本
regulatory_anomaly|连3日偏离≥板块阈值或换手3日均≥前5日30倍且累≥20%|按交易所异动口径陈述|盘后日线入库|ST取快照偏差;缺行近2日测算;达线非必发公告
"""
_SPEC_TEXT = {ln.split("|", 1)[0]: ln.split("|", 1)[1] for ln in _SPEC_DOC.strip().splitlines()}


def _mk_spec(row: tuple[str, str, str, dict[str, float]]) -> DetectorSpec:
    k, lb, sev, thr = row
    flds = tuple(_SPEC_FIELDS[k].split())
    tbls = tuple(dict.fromkeys(f.partition(".")[0] for f in flds))
    rule, defn, upd, modes = _SPEC_TEXT[k].split("|")
    ver, verify = ("r2" if k == "regulatory_anomaly" else "r1"), _VERIFY_OVR.get(k, "kline")
    args = (k, lb, sev, thr, flds, verify, ver, rule, defn, tbls, upd, tuple(modes.split(";")))
    return DetectorSpec(*args)


TRIAGE_DETECTORS: tuple[DetectorSpec, ...] = tuple(_mk_spec(r) for r in _SPEC_META)
SPEC_BREAK_MA20, SPEC_DROP_SHARP, SPEC_LIMIT_UP_STATE = TRIAGE_DETECTORS[:3]
SPEC_NEW_ANNOUNCEMENT, SPEC_DRAGON_TIGER, SPEC_VOLUME_SPIKE = TRIAGE_DETECTORS[3:6]
SPEC_NEW_HIGH_LOW, SPEC_SECTOR_MOVE, SPEC_UNLOCK_SOON = TRIAGE_DETECTORS[6:9]
SPEC_REGULATORY_ANOMALY = TRIAGE_DETECTORS[9]

_FIELD_TABLES: dict[str, Any] = {}


def _field_tables() -> dict[str, Any]:
    if not _FIELD_TABLES:
        from app.models import market_data as md  # noqa: PLC0415
        from app.models.daily_basic import DailyBasicIndicator  # noqa: PLC0415
        from app.models.index_daily import IndexDaily  # noqa: PLC0415
        from app.models.quote import DailyQuote  # noqa: PLC0415
        from app.models.sw_industry import SwIndustryMember  # noqa: PLC0415

        ms: tuple[Any, ...] = (
            DailyQuote,
            md.StockPriceLimit,
            md.Announcement,
            md.DragonTigerEntry,
            SwIndustryMember,
            md.ShareFloat,
            IndexDaily,
            DailyBasicIndicator,
        )
        _FIELD_TABLES.update({m.__tablename__: m for m in ms})
    return _FIELD_TABLES


def _assert_detectors() -> None:
    keys, tables = [s.key for s in TRIAGE_DETECTORS], _field_tables()
    if len(keys) != 10 or len(set(keys)) != 10:
        raise RuntimeError(f"探测器必须为 10 个不重复 key：{keys}")
    for s in TRIAGE_DETECTORS:
        if s.severity not in SEVERITY_RANK or not s.thresholds or not s.required_fields:
            raise RuntimeError(f"{s.key} 的 severity/thresholds/required_fields 非法")
        if any(
            not getattr(s, a).strip() for a in ("version", "rule_text", "definition", "update_note")
        ):
            raise RuntimeError(f"{s.key} 存在空来源字段")
        fm = s.failure_modes
        bad_fm = len(fm) < 3 or any(not m.strip() for m in fm) or len(set(fm)) != len(fm)
        if not s.source_tables or bad_fm:
            raise RuntimeError(f"{s.key} 的 source_tables 或 failure_modes 不合契约")
        if bad := [t for t in s.source_tables if t not in tables]:
            raise RuntimeError(f"{s.key} 的 source_tables 指向未知表：{bad}")
        for fn in s.required_fields:
            tbl, _, col = fn.partition(".")
            if (model := tables.get(tbl)) is None or col not in model.__table__.columns:
                raise RuntimeError(f"{s.key} 的 required_fields 表或列不存在：{fn}")
            if fn.startswith("turnover_rate") and fn.endswith("_f"):
                raise RuntimeError("禁止用带 _f 后缀的换手率列")


_assert_detectors()
SPEC_BY_KEY: dict[str, DetectorSpec] = {s.key: s for s in TRIAGE_DETECTORS}


def with_provenance(item: TriageItem) -> TriageItem:
    s = SPEC_BY_KEY[item.detector]
    return replace(
        item,
        rule_text=s.rule_text,
        rule_version=s.version,
        source_table=item.source_table or s.source_tables[0],
    )


def unavailable_labels(keys: Iterable[str]) -> list[str]:
    asked = set(keys)
    return [s.label for s in TRIAGE_DETECTORS if s.key in asked]


def make_context_for_test(*, as_of: date, **kw: Any) -> TriageContext:
    ctx = TriageContext(as_of=as_of, unavailable=set(kw.get("unavailable") or ()))
    for k in ("names", "sector_pct", "sector_rank", "sector_of", "sector_name"):
        setattr(ctx, k, dict(kw.get(k) or {}))
    wraps = (
        ("quotes", QuoteRow),
        ("dragon_tiger", DtRow),
        ("unlocks", UnlockRow),
        ("turnover", TurnoverRow),
    )
    for k, cls in wraps:
        setattr(ctx, k, {s: [cls(*r) for r in rs] for s, rs in (kw.get(k) or {}).items()})
    ctx.limits = {s: LimitRow(*r) for s, r in (kw.get("limits") or {}).items()}
    ctx.announcements = {s: list(rs) for s, rs in (kw.get("announcements") or {}).items()}
    so = kw.get("symbols_order")
    ctx.symbols_order = (
        [*ctx.names, *(s for s in ctx.quotes if s not in ctx.names)] if so is None else list(so)
    )
    return ctx


def _detect_break_ma20(spec: DetectorSpec, ctx: TriageContext, sym: str) -> TriageItem | None:
    rows, days = ctx.quotes.get(sym) or [], int(spec.thresholds["ma_days"])
    if len(rows) < days + 1:
        return None
    win = rows[-(days + 1) :]
    t, p = win[-1], win[-2]
    ma_t, ma_p = sum(r.close for r in win[1:]) / days, sum(r.close for r in win[:-1]) / days
    if not (t.close < ma_t and p.close >= ma_p):
        return None
    fs = (_F("收盘", round(t.close, 2), "元"), _F(f"MA{days}", round(ma_t, 2), "元"))
    return _hit(
        spec, ctx, sym, f"跌破 {days} 日线", fs, day_pct=round(_pct(t.close, t.pre_close), 2)
    )


def _detect_drop_sharp(spec: DetectorSpec, ctx: TriageContext, sym: str) -> TriageItem | None:
    rows = ctx.quotes.get(sym) or []
    if len(rows) < 6:
        return None
    day, five = _pct(rows[-1].close, rows[-1].pre_close), _pct(rows[-1].close, rows[-6].close)
    thr = spec.thresholds
    if day > thr["day_pct"] and five > thr["five_day_pct"]:
        return None
    hl = "今天跌得急" if day <= thr["day_pct"] else "5 日跌幅偏大"
    fs = (_F("当日涨跌", round(day, 2), "%"), _F("5 日涨跌", round(five, 2), "%"))
    return _hit(spec, ctx, sym, hl, fs, day_pct=round(day, 2))


def _detect_volume_spike(spec: DetectorSpec, ctx: TriageContext, sym: str) -> TriageItem | None:
    rows, n = ctx.quotes.get(sym) or [], int(spec.thresholds["avg_days"])
    if len(rows) < n + 1 or (avg := sum(r.amount for r in rows[-n - 1 : -1]) / n) <= 0:
        return None
    t = rows[-1]
    ratio, pct = t.amount / avg, _pct(t.close, t.pre_close)
    if ratio < spec.thresholds["amount_ratio"] or abs(pct) < spec.thresholds["abs_pct"]:
        return None
    fs = (_F(f"量比({n}日)", round(ratio, 2), "倍"), _F("当日涨跌", round(pct, 2), "%"))
    return _hit(spec, ctx, sym, "放量异动", fs, day_pct=round(pct, 2))


def _detect_limit_up_state(spec: DetectorSpec, ctx: TriageContext, sym: str) -> TriageItem | None:
    if (lim := ctx.limits.get(sym)) is None or lim.up_limit <= 0:
        return None
    board = lim.up_limit - spec.thresholds["touch_tolerance"]
    if lim.close >= board:
        hl, sev = "涨停", "attention"
    elif lim.high >= board:
        hl, sev = "炸板：盘中触及涨停，收盘在板下", "risk"
    else:
        return None
    fs = (
        _F("涨停价", round(lim.up_limit, 2), "元"),
        _F("收盘", round(lim.close, 2), "元"),
        _F("最高", round(lim.high, 2), "元"),
    )
    dp = round(_pct(lim.close, lim.pre_close), 2) if lim.pre_close > 0 else None
    return _hit(spec, ctx, sym, hl, fs, "stock_price_limits", sev=sev, day_pct=dp)


def _detect_new_announcement(spec: DetectorSpec, ctx: TriageContext, sym: str) -> TriageItem | None:
    if not (rows := ctx.announcements.get(sym) or []):
        return None
    top, eq = rows[0], [r for r in rows if r.category == "equity_change"]
    fs = [_F("公告条数", str(len(rows)), "条")]
    if eq:
        fs.append(_F("权益变动", str(len(eq)), "条"))
    if top.announcement_time is not None:
        fs.append(_F("最近公告", top.announcement_time.strftime("%m-%d %H:%M"), ""))
    hl = ("权益变动公告：" if eq else "新公告：") + top.title[:60]
    return _hit(spec, ctx, sym, hl, fs, "announcements")


def _detect_dragon_tiger(spec: DetectorSpec, ctx: TriageContext, sym: str) -> TriageItem | None:
    if not (rows := ctx.dragon_tiger.get(sym) or []):
        return None
    net = sum(r.net_amount for r in rows)
    fs = (_F("上榜次数", str(len(rows)), "次"), _F("净额", round(net / 1e4, 1), "万元"))
    return _hit(
        spec,
        ctx,
        sym,
        f"近 {len(rows)} 次上榜，净额 {net / 1e4:.0f} 万",
        fs,
        "dragon_tiger_entries",
    )


def _detect_new_high_low(spec: DetectorSpec, ctx: TriageContext, sym: str) -> TriageItem | None:
    rows, days = ctx.quotes.get(sym) or [], int(spec.thresholds["days"])
    if len(rows) < max(days, MIN_HISTORY_DAYS) + 1:
        return None
    win = rows[-(days + 1) :]
    t, hi, lo = win[-1], max(r.close for r in win[:-1]), min(r.close for r in win[:-1])
    if t.close > hi:
        hl, lb, ref, sev = f"创 {days} 日新高", f"前 {days} 日最高", hi, "attention"
    elif t.close < lo:
        hl, lb, ref, sev = f"创 {days} 日新低", f"前 {days} 日最低", lo, None
    else:
        return None
    fs = (_F("收盘", round(t.close, 2), "元"), _F(lb, round(ref, 2), "元"))
    return _hit(spec, ctx, sym, hl, fs, sev=sev, day_pct=round(_pct(t.close, t.pre_close), 2))


def _detect_sector_move(spec: DetectorSpec, ctx: TriageContext, sym: str) -> TriageItem | None:
    code, thr = ctx.sector_of.get(sym), spec.thresholds
    pct, rank = ctx.sector_pct.get(code or ""), ctx.sector_rank.get(code or "")
    if (
        not code
        or pct is None
        or rank is None
        or rank < 1.0 - thr["top_ratio"]
        or abs(pct) < thr["min_abs_pct"]
    ):
        return None
    top_p = f"前 {max(1.0, round((1.0 - rank) * 100, 1)):.0f}%"
    fs = (_F("板块涨跌", round(pct, 2), "%"), _F("全市场分位", top_p, ""))
    hl = f"{ctx.sector_name.get(code) or code} 板块当日 {pct:+.2f}%"
    return _hit(spec, ctx, sym, hl, fs, "sw_industry_members+daily_quotes")


def _detect_unlock_soon(spec: DetectorSpec, ctx: TriageContext, sym: str) -> TriageItem | None:
    if not (rows := ctx.unlocks.get(sym) or []):
        return None
    days = int(spec.thresholds["days"])
    win_end = ctx.as_of + timedelta(days=days)
    sh: dict[date, float] = {}
    rt: dict[date, float] = {}
    for r in rows:
        if ctx.as_of < r.float_date <= win_end:
            sh[r.float_date] = sh.get(r.float_date, 0.0) + (r.float_share or 0.0)
            if r.float_ratio is not None:
                rt[r.float_date] = rt.get(r.float_date, 0.0) + r.float_ratio
    hits = [(d, sh[d], rt[d]) for d in sorted(rt) if rt[d] >= spec.thresholds["min_ratio"]]
    if not hits:
        return None
    rh = [h for h in hits if h[2] >= spec.thresholds["risk_ratio"]]
    day, share, ratio = (rh or hits)[0]
    sw = share / 10_000.0
    fs = [
        _F("解禁股数", round(sw, 2), "万股"),
        _F("占总股本比", round(ratio, 2), "%"),
        _F("解禁日", f"{day:%m-%d}"),
    ]
    if len(hits) > 1:
        fs.append(_F(f"{days} 天内解禁", str(len(hits)), "次"))
    hl = f"{days} 天内解禁 {sw:,.0f} 万股（占总股本 {ratio:.1f}%），解禁日 {day:%m-%d}"
    return _hit(spec, ctx, sym, hl, fs, "share_floats", sev="risk" if rh else "attention")


def _is_consecutive(dates: list[date], pos: dict[date, int]) -> bool:
    return (
        bool(dates)
        and all(d in pos for d in dates)
        and pos[dates[-1]] - pos[dates[0]] == len(dates) - 1
    )


def _trig_reachable(trig: Any, d_dir: str) -> tuple[str, str, float] | None:
    if trig is not None and d_dir == "up" and 0 < trig.needed_pct <= trig.limit_pct:
        return "涨", "≥", trig.needed_pct
    if trig is not None and d_dir == "down" and -trig.limit_pct <= trig.needed_pct < 0:
        return "跌", "≤", abs(trig.needed_pct)
    return None


def _detect_regulatory_anomaly(
    spec: DetectorSpec, ctx: TriageContext, sym: str
) -> TriageItem | None:
    rows = ctx.quotes.get(sym) or []
    if len(rows) < spec.thresholds["window_days"] or rows[-1].trade_date != ctx.as_of:
        return None
    rule = ra.resolve_rule(ctx.exchanges.get(sym), ctx.boards.get(sym), _name(ctx, sym))
    if not (idx := ctx.index_pct.get(rule.benchmark_code) or {}):
        return None
    lim = ctx.limits.get(sym)
    trig_lim = (
        (lim.up_limit / lim.pre_close - 1.0) * 100.0
        if lim and lim.pre_close > 0 and lim.up_limit > 0
        else rule.price_limit_pct
    )
    pos, thit, trows = {d: i for i, d in enumerate(sorted(idx))}, None, ctx.turnover.get(sym) or []
    if len(trows) >= 8 and _is_consecutive([r.trade_date for r in trows[-8:]], pos):
        s3 = sum(r.turnover_rate for r in trows[-3:])
        s5 = sum(r.turnover_rate for r in trows[-8:-3])
        if (a5 := s5 / 5.0) > 0 and (a3 := s3 / 3.0) >= 30.0 * a5 and s3 >= 20.0:
            thit = (a3, a5, a3 / a5, s3)
    dp, src = round(_pct(rows[-1].close, rows[-1].pre_close), 2), "daily_quotes+index_dailies"

    def _to_item() -> TriageItem | None:
        if thit is None:
            return None
        a3, a5, rt, s3 = thit
        hl = (
            f"换手率异动：3日均换手 {a3:.2f}%（前5日均 {a5:.2f}% 的 {rt:.1f} 倍），"
            f"3日累计 {s3:.2f}%"
        )
        fs = (
            _F("3日累计换手", round(s3, 2), "%"),
            _F("3日均换手", round(a3, 2), "%"),
            _F("前5日均", round(a5, 2), "%"),
            _F("倍数", round(rt, 1), "倍"),
            _F("基准", rule.benchmark_name),
        )
        t_src = "daily_basic_indicators"
        return _hit(spec, ctx, sym, hl, fs, t_src, sev="attention", day_pct=dp, source_table=t_src)

    devs = [
        None if (ip := idx.get(r.trade_date)) is None else _pct(r.close, r.pre_close) - ip
        for r in rows
    ]
    dev3 = (
        ra.window_sum(devs, 3) if _is_consecutive([r.trade_date for r in rows[-3:]], pos) else None
    )
    if dev3 is None:
        if thit is not None:
            return _to_item()
        tail = devs[-2:]
        if (
            len(tail) < 2
            or any(v is None for v in tail)
            or not _is_consecutive([r.trade_date for r in rows[-2:]], pos)
        ):
            return None
        d_dir = "up" if sum(v for v in tail if v is not None) >= 0 else "down"
        trig = ra.next_day_trigger(
            rows[-1].close, devs, rule.threshold_pct, trig_lim, direction=d_dir
        )
        if (rinfo := _trig_reachable(trig, d_dir)) is None or trig is None:
            return None
        verb, _, mag = rinfo
        hl = f"明日{verb} {mag:.2f}% 触发监管异动线（3 日窗口含停牌，按最近 2 日测算）"
        fs = (
            _F("3日偏离", "窗口缺行"),
            _F("阈值", rule.threshold_pct, "%"),
            _F("基准", rule.benchmark_name),
            _F("明日触发价", trig.price, "元"),
            _F(f"还需{verb}", mag, "%"),
        )
        return _hit(spec, ctx, sym, hl, fs, src, sev="attention", day_pct=dp)

    d_dir = "up" if dev3 >= 0 else "down"
    status = ra.status_of(dev3, rule.threshold_pct, direction=d_dir)
    if status == "watch":
        return _to_item()
    events = ra.find_events(devs, rule.threshold_pct, direction=d_dir)
    ev10 = ra.count_events(events, len(devs), ra.SEVERE_COUNT_DAYS)
    flags = ra.severe_flags(devs, events, direction=d_dir)
    trig = ra.next_day_trigger(rows[-1].close, devs, rule.threshold_pct, trig_lim, direction=d_dir)
    flist = [
        _F("3日偏离", round(dev3, 2), "%"),
        _F("阈值", rule.threshold_pct, "%"),
        _F("基准", rule.benchmark_name),
        _F("10日异动", ev10, "次"),
    ]
    thr_txt = f"3 日偏离 {dev3:+.2f}%（{rule.board}阈值 {rule.threshold_pct:.0f}%）"
    if status == "triggered":
        hl, sev = f"已达监管异动线：{thr_txt}", "risk"
    elif (rinfo := _trig_reachable(trig, d_dir)) is not None and trig is not None:
        verb, op, mag = rinfo
        hl, sev = (
            f"临近监管异动线：明日{verb} {mag:.2f}% 触发（{op}{trig.price:.2f} 元）",
            "attention",
        )
        flist.extend((_F("明日触发价", trig.price, "元"), _F(f"还需{verb}", mag, "%")))
    else:
        hl, sev = f"临近监管异动线：{thr_txt}", "attention"
        if trig is not None and (
            (d_dir == "up" and trig.needed_pct <= 0) or (d_dir == "down" and trig.needed_pct >= 0)
        ):
            flist.append(_F("明日触发", "持平即触发"))
    if thit is not None:
        flist.append(_F("换手率口径", f"达标（{thit[2]:.1f} 倍）"))
    if flags:
        flist.append(_F("严重异常", " · ".join(flags)))
    return _hit(spec, ctx, sym, hl, flist, src, sev=sev, day_pct=dp)


_RUNNERS: dict[str, Callable[[DetectorSpec, TriageContext, str], TriageItem | None]] = {
    s.key: globals()[f"_detect_{s.key}"] for s in TRIAGE_DETECTORS
}


def detect(spec: DetectorSpec, ctx: TriageContext, symbol: str) -> TriageItem | None:
    return _RUNNERS[spec.key](spec, ctx, symbol)


def run_detectors(ctx: TriageContext) -> list[TriageItem]:
    out = [
        it
        for sym in ctx.symbols_order
        for s in TRIAGE_DETECTORS
        if (it := _RUNNERS[s.key](s, ctx, sym))
    ]
    return out
