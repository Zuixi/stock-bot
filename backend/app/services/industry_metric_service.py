"""Industry research service: ingest, derived metrics, cycle evaluation, dashboard."""

from __future__ import annotations

import calendar
import logging
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.redis import CacheClient
from app.models.industry_research import IndustryMetric, IndustrySignal
from app.repositories import daily_basic_repo
from app.repositories import industry_metric_repo as repo
from app.schemas import industry as sc
from app.services import cycle_engine
from app.services import industry_ingest_diff as idiff
from app.services import industry_registry as reg
from app.services.industry_mock_data import build_industry_mock_points
from app.services.industry_registry import IndustryConfig, MetricDef

logger = logging.getLogger(__name__)

DASHBOARD_CACHE_TTL = SERIES_CACHE_TTL = 60
SPARK_POINTS, SERIES_DEFAULT_RANGE, SERIES_MAX_LIMIT = 24, "1y", 5000
SERIES_RANGE_UNITS: dict[str, int] = {"d": 1, "w": 7, "m": 31, "y": 366}
SERIES_MAX_DAYS = 999 * SERIES_RANGE_UNITS["y"]
_CN_TZ = ZoneInfo("Asia/Shanghai")
AS_OF_FROM_PUBLISHED, AS_OF_FROM_PERIOD = "published_at", "period"
COVERAGE_EXTRA_KEYS: tuple[str, ...] = ("coverage", "weight_coverage", "member_coverage")
IMPORT_ALLOWED_SOURCES = {"manual", "stats_gov"}
_DELTA_LABELS = dict(
    p.split(":")
    for p in "daily:日环比 weekly:周环比 monthly:月环比 quarterly:季环比 yearly:年同比".split()
)
_AKSHARE_SPECS = [
    ("hog_price", "akshare_soozhu", "fetch_hog_price_trend", "日期", "价格", 100.0),
    ("corn_price", "akshare_soozhu", "fetch_corn_price", "日期", "价格", 100.0),
    ("soybean_meal_price", "akshare_soozhu", "fetch_soybean_meal_price", "日期", "价格", 100.0),
    ("lh_future_main", "akshare_sina", "fetch_lh_future_daily", "date", "close", 100000.0),
]
_DERIVED_INPUTS = {
    "hog_corn_ratio": {"hog_price", "corn_price"},
    "sow_inventory_mom": {"sow_inventory"},
}
_FC = "symbol:代码 name:名称 latest_price:最新价 total_mv_yi:总市值(亿) pe_ttm:PE(TTM) pb:PB"
_FIXED_COLS = [
    (k, lb, k not in ("symbol", "name")) for k, lb in (s.split(":") for s in _FC.split())
]
_ROW_KEYS = (
    "industry_key stock_id metric_key source source_tier freq period value unit extra".split()
)


class UnknownIndustryError(ValueError):
    pass


class UnknownMetricError(ValueError):
    pass


@dataclass(frozen=True)
class SeriesRange:
    text: str
    days: int | None
    limit: int

    def period_from(self, today: date | None = None) -> date | None:
        if self.days is None:
            return None
        try:
            return (today or date.today()) - timedelta(days=self.days)
        except OverflowError:
            logger.warning("series range %s underflows date range; unbounded", self.text)
            return None


def parse_series_range(range_key: str) -> SeriesRange | None:
    key = range_key.strip().lower()
    if key == "all":
        return SeriesRange(key, None, SERIES_MAX_LIMIT)
    unit, digits = key[-1:], key[:-1]
    if unit not in SERIES_RANGE_UNITS or not digits.isdigit():
        return None
    n = int(digits)
    if n <= 0 or (days := n * SERIES_RANGE_UNITS[unit]) > SERIES_MAX_DAYS:
        return None
    return SeriesRange(f"{days}d", days, min(days + 1, SERIES_MAX_LIMIT))


def _pick(obj: Any, keys: str) -> dict[str, Any]:
    return {k: getattr(obj, k) for k in keys.split()}


def _pit_as_of(row: IndustryMetric | None) -> tuple[date | None, str | None]:
    if row is None:
        return None, None
    if row.published_at is not None:
        return row.published_at.astimezone(_CN_TZ).date(), AS_OF_FROM_PUBLISHED
    return row.period, AS_OF_FROM_PERIOD


def _missing_info(row: IndustryMetric | None) -> tuple[str | None, float | None]:
    if row is None or not isinstance(row.extra, dict):
        return None, None
    raw = row.extra.get("missing_reason")
    reason = raw if isinstance(raw, str) and raw else None
    for k in COVERAGE_EXTRA_KEYS:
        v = row.extra.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return reason, float(v)
    return reason, None


def _stamp_caliber(cfg: IndustryConfig, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for r in rows:
        if r.get("caliber_version") is None:
            m = cfg.metric(r["metric_key"])
            r["caliber_version"] = m.caliber_version if m is not None else None
    return rows


def _require_scope(scope_key: str) -> IndustryConfig:
    if (cfg := reg.get_industry(scope_key)) is None:
        raise UnknownIndustryError(f"Scope '{scope_key}' is not configured in registry")
    return cfg


def _require_industry(industry_key: str) -> IndustryConfig:
    cfg = _require_scope(industry_key)
    if not cfg.is_industry:
        raise UnknownIndustryError(f"Scope '{industry_key}' is not a productized industry")
    return cfg


def _require_metric(cfg: IndustryConfig, metric_key: str) -> MetricDef:
    if (m := cfg.metric(metric_key)) is None:
        raise UnknownMetricError(f"Metric '{metric_key}' is not defined for '{cfg.key}'")
    return m


def _row(
    ik: str, m: MetricDef, src: str, freq: str, period: date, val: float | None, **kw: Any
) -> dict[str, Any]:
    vals = (ik, 0, m.key, src, m.tier, freq, period, val, m.unit or None, None)
    return {**dict(zip(_ROW_KEYS, vals)), **kw}


def _fv(v: Any) -> float | None:
    return float(v) if v is not None else None


async def _hist(
    db: AsyncSession, ik: str, mk: str, lim: int, freq: str, src: str | None = None
) -> list[IndustryMetric]:
    return await repo.get_metric_history(db, ik, mk, limit=lim, freq=freq, source=src)


def _point_out(r: IndustryMetric) -> sc.MetricHistoryPointOut:
    ao, aos, (miss, cov) = *_pit_as_of(r), _missing_info(r)
    d = _pick(r, "period source freq published_at caliber_version")
    d.update(value=_fv(r.value), as_of=ao, as_of_source=aos, missing_reason=miss, coverage=cov)
    return sc.MetricHistoryPointOut.model_validate(d)


# ── Fetchers ──────────────────────────────────────────────────────────────
async def _fetch_akshare_rows(
    cfg: IndustryConfig, months: int = 37, client: Any = None
) -> list[dict[str, Any]]:
    if client is None:
        from app.core.providers.akshare_client import get_akshare_client

        client = get_akshare_client()
    rows, today, tail = [], date.today(), max(45, months * 31)
    for mk, src, attr, dcol, vcol, vmax in _AKSHARE_SPECS:
        if (m := cfg.metric(mk)) is None:
            continue
        try:
            df = await getattr(client, attr)()
            for _, r in df.tail(tail).iterrows():
                period, val = date.fromisoformat(str(r[dcol])[:10]), float(r[vcol])
                if period <= today and 0 < val < vmax:
                    rows.append(_row(cfg.key, m, src, "daily", period, val))
                elif period <= today:
                    logger.warning("AKShare %s out-of-range %s @ %s", mk, val, period)
        except Exception as exc:
            logger.warning("AKShare %s fetch failed (skipped): %s", mk, exc)
    return rows


async def _fetch_caaa_sow_row(cfg: IndustryConfig, client: Any = None) -> list[dict[str, Any]]:
    if (m := cfg.metric("sow_inventory")) is None:
        return []
    if client is None:
        from app.core.providers.caaa_client import get_caaa_client

        client = get_caaa_client()
    try:
        data = await client.fetch_latest_sow_inventory()
    except Exception as exc:
        logger.warning("CAAA sow fetch raised (skipped): %s", exc)
        return []
    if data is None:
        return []
    ex = {"article_url": data["article_url"], "mom_pct": data.get("mom_pct")}
    return [
        _row(cfg.key, m, "caaa", "monthly", data["period"], data["inventory_wan_tou"], extra=ex)
    ]


async def _fetch_xuantian_capacity_rows(
    cfg: IndustryConfig, client: Any = None
) -> list[dict[str, Any]]:
    if client is None:
        from app.core.providers.xuantian_client import get_xuantian_client  # noqa: PLC0415

        client = get_xuantian_client()
    try:
        parsed = await client.fetch_capacity()
    except Exception as exc:
        logger.warning("Xuantian capacity fetch raised (skipped): %s", exc)
        return []
    out: list[dict[str, Any]] = []
    for it in parsed or []:
        ex = {"channel": "xuantian", "raw_period": it["raw_period"]}
        for mk, val in it["values"].items():
            if (m := cfg.metric(mk)) is not None:
                out.append(_row(cfg.key, m, "xuantian", it["freq"], it["period"], val, extra=ex))
    return out


# ── Ingest & incremental gating ───────────────────────────────────────────
def _covered_purge_keys(covered: set[str]) -> set[str]:
    return covered | {d for d, inputs in _DERIVED_INPUTS.items() if inputs <= covered}


async def _gated_xuantian_fetch(
    db: AsyncSession, cfg: IndustryConfig, *, force: bool
) -> tuple[list[dict[str, Any]], str, dict[str, Any], list[dict[str, Any]]]:
    now, state = datetime.now(UTC), await repo.get_ingest_state(db, cfg.key, "xuantian")
    if not idiff.is_due(state.next_due_at if state else None, now, force=force) or not (
        parsed := await _fetch_xuantian_capacity_rows(cfg)
    ):
        return [], "not_due", {}, []
    new_hash = idiff.canonical_content_hash(parsed)
    if state and state.content_hash == new_hash:
        await repo.touch_ingest_state(db, cfg.key, "xuantian", last_checked_at=now)
        return [], "unchanged", {}, []
    attrs = "industry_key stock_id metric_key source source_tier freq period unit extra"
    existing = [
        {**_pick(r, attrs), "value": _fv(r.value)}
        for r in await repo.list_metric_rows(db, cfg.key, source="xuantian")
    ]
    act = idiff.compute_ingest_actions(parsed, existing)
    to_write = act["new"] + act["changed"]
    xt_s = dict(new=len(act["new"]), changed=len(act["changed"]), unchanged=act["unchanged_count"])
    xt_s["orphaned"] = act["orphaned_count"]
    last_ok = now if to_write else (state.last_success_at if state else None)
    st_row: dict[str, Any] = dict(industry_key=cfg.key, source="xuantian", last_success_at=last_ok)
    st_row.update(last_period=max(r["period"] for r in parsed), content_hash=new_hash)
    st_row.update(next_due_at=idiff.next_due("xuantian", now), stats=xt_s)
    await repo.upsert_ingest_state(db, st_row)
    return to_write, ("full" if state is None else "incremental"), xt_s, act["revisions"]


async def ingest_industry_metrics(
    db: AsyncSession,
    industry_key: str = "pig",
    source: str | None = None,
    months: int = 37,
    *,
    force: bool = False,
) -> dict[str, Any]:
    cfg, source = _require_industry(industry_key), source or settings.industry_data_source
    xt_stats: dict[str, Any] = {}
    xt_revs: list[dict[str, Any]] = []
    if source == "mock":
        rows, gating = build_industry_mock_points(cfg, months=months), "full"
    elif source == "akshare":
        xt_rows, gating, xt_stats, xt_revs = await _gated_xuantian_fetch(db, cfg, force=force)
        rows = await _fetch_akshare_rows(cfg, months) + await _fetch_caaa_sow_row(cfg) + xt_rows
    else:
        raise ValueError(f"Unknown industry data source: {source}")
    rps = [{"industry_key": cfg.key, **asdict(rp)} for rp in cfg.reference_points]
    await repo.upsert_reference_points(db, rps)
    upserted = await repo.upsert_metrics(db, _stamp_caliber(cfg, rows))
    covered = {r["metric_key"] for r in rows}
    pk = _covered_purge_keys(covered)
    purged = derived_n = 0
    sig: IndustrySignal | None
    if upserted > 0:
        if source != "mock" and pk:
            purged = await repo.delete_rows_by_source(
                db, cfg.key, ["mock", "derived"], metric_keys=sorted(pk)
            )
        derived_n = await _compute_derived_metrics(db, cfg)
        sig = await evaluate_and_store_signal(db, cfg)
    else:
        sig = await repo.latest_signal(db, cfg.key)
    res: dict[str, Any] = dict(source=source, gating=gating, upserted=upserted, purged=purged)
    res.update(derived_upserted=derived_n, covered_metrics=sorted(covered))
    res["signal"] = sig.signal_type if sig else None
    if source == "akshare":
        res["stats"] = xt_stats
        res["revisions"] = [{**rev, "period": rev["period"].isoformat()} for rev in xt_revs]
    return res


def _rollup_monthly_rows(
    cfg: IndustryConfig, m: MetricDef, rows: list[IndustryMetric]
) -> list[dict[str, Any]]:
    by_key: dict[tuple[str, date], IndustryMetric] = {}
    for r in rows:
        if r.value is not None:
            d = r.period
            by_key[(r.source, date(d.year, d.month, calendar.monthrange(d.year, d.month)[1]))] = r
    ex = {"rollup": "last_daily"}
    return [
        _row(cfg.key, m, src, "monthly", p, float(cast(float, r.value)), extra=ex)
        for (src, p), r in sorted(by_key.items())
    ]


def _hogs_by_month(pts: list[tuple[date, float]]) -> dict[tuple[int, int], float]:
    picked: dict[tuple[int, int], tuple[date, float]] = {}
    for d, v in pts:
        if v and v > 0 and ((cur := picked.get((d.year, d.month))) is None or d > cur[0]):
            picked[(d.year, d.month)] = (d, v)
    return {k: v for k, (_, v) in picked.items()}


def _annualize_hogs(pts: list[tuple[date, float]]) -> float | None:
    by_m = _hogs_by_month(pts)
    if not (ms := sorted(by_m)):
        return None
    return float(sum(by_m[k] for k in ms[-12:])) if len(ms) >= 12 else float(by_m[ms[-1]]) * 12


def _hogs_ttm_ready(pts: list[tuple[date, float]]) -> bool:
    return len(_hogs_by_month(pts)) >= 12


async def _compute_derived_metrics(db: AsyncSession, cfg: IndustryConfig) -> int:
    rollups = [
        r
        for m in cfg.metrics
        if m.rollup_monthly
        for r in _rollup_monthly_rows(cfg, m, await _hist(db, cfg.key, m.key, 4000, "daily"))
    ]
    total = await repo.upsert_metrics(db, _stamp_caliber(cfg, rollups)) if rollups else 0
    derived: list[dict[str, Any]] = []

    def _drv(m: MetricDef, f: str, p: date, v: float, **kw: Any) -> dict[str, Any]:
        return _row(cfg.key, m, "derived", f, p, v, **kw)

    td = reg.TIER_DERIVED
    if (rd := cfg.metric("hog_corn_ratio")) is not None:
        for freq in ("daily", "monthly"):
            hr = await _hist(db, cfg.key, "hog_price", 400, freq)
            cr = await _hist(db, cfg.key, "corn_price", 400, freq)
            hogs = {r.period: float(r.value) for r in hr if r.value is not None}
            corns = {r.period: float(r.value) for r in cr if r.value is not None}
            for p in sorted(set(hogs) & set(corns)):
                if corns[p]:
                    derived.append(_drv(rd, freq, p, round(hogs[p] / corns[p], 4), source_tier=td))
    if (md := cfg.metric("sow_inventory_mom")) is not None:
        sow_def, by_p = cfg.metric("sow_inventory"), dict[date, list[IndustryMetric]]()
        for r in await _hist(db, cfg.key, "sow_inventory", 240, "monthly"):
            if r.value is not None:
                by_p.setdefault(r.period, []).append(r)
        sow = [pk for rs in by_p.values() if (pk := _pick_row(sow_def, rs)) is not None]
        for prev, cur in zip(sow, sow[1:], strict=False):
            if prev.value:
                pct = (float(cast(float, cur.value)) - float(prev.value)) / float(prev.value) * 100
                derived.append(_drv(md, "monthly", cur.period, round(pct, 4), source_tier=td))
    mc, hd = cfg.metric("mcap_per_head"), cfg.metric("company.hogs_sold_monthly")
    if mc is not None and hd is not None:
        by_s: dict[int, list[tuple[date, float]]] = {}
        for r in await repo.get_company_metric_history(
            db, cfg.key, hd.key, limit=4000, freq="monthly"
        ):
            if r.value is not None:
                by_s.setdefault(r.stock_id, []).append((r.period, float(r.value)))
        for sid, pts in by_s.items():
            if (ann := _annualize_hogs(pts)) is None or ann <= 0:
                continue
            basic = await daily_basic_repo.get_latest_daily_basic(db, sid)
            if basic is not None and basic.total_mv is not None:
                ex = {"annualized": not _hogs_ttm_ready(pts), "annual_hogs_wan": round(ann, 2)}
                val = round(float(basic.total_mv) / ann, 2)
                derived.append(_drv(mc, mc.freq, date.today(), val, stock_id=sid, extra=ex))
    return total + await repo.upsert_metrics(db, _stamp_caliber(cfg, derived))


async def evaluate_and_store_signal(db: AsyncSession, cfg: IndustryConfig) -> IndustrySignal:
    grouped = await repo.latest_rows_by_metric(db, [cfg.key])
    vals = {
        k: _fv(r.value) if (r := _pick_latest(cfg, grouped, k)) else None
        for k in ("hog_corn_ratio", "hog_price", "industry_cost_avg")
    }
    sow_m = [
        float(r.value)
        for r in await _hist(db, cfg.key, "sow_inventory_mom", 12, "monthly")
        if r.value is not None
    ]
    rat_s = [
        float(r.value)
        for r in await _hist(db, cfg.key, "hog_corn_ratio", 30, "daily")
        if r.value is not None
    ]
    cin = cycle_engine.CycleInput(
        vals["hog_corn_ratio"], vals["hog_price"], vals["industry_cost_avg"], sow_m, rat_s
    )
    out = cycle_engine.evaluate_pig_cycle(cin, cfg)
    sig: dict[str, Any] = dict(industry_key=cfg.key, phase=out.phase, signal_type=out.signal)
    sig.update(positions=[asdict(s) for s in out.positions], reason="；".join(out.reasons))
    sig.update(basis=out.basis, effective_date=date.today())
    return await repo.upsert_signal(db, sig)


# ── Query side ────────────────────────────────────────────────────────────
def _pick_row(m: MetricDef | None, rows: list[IndustryMetric]) -> IndustryMetric | None:
    if m is None or not rows:
        return None
    freq, by_src, fallback = m.freq, {}, {}
    for r in rows:
        d = getattr(r, "__dict__", None)
        if d is not None and "freq" in d and "source" in d:
            rf, rs = d["freq"], d["source"]
        else:
            rf, rs = r.freq, r.source
        if rf == freq:
            by_src[rs] = r
        elif not by_src:
            fallback[rs] = r
    pool = by_src or fallback
    for s in m.sources:
        if s in pool:
            return pool[s]
    return max(pool.values(), key=lambda r: r.period)


def _pick_latest(
    cfg: IndustryConfig, grouped: dict[str, Any], metric_key: str
) -> IndustryMetric | None:
    return _pick_row(cfg.metric(metric_key), grouped.get(metric_key, []))


def _caliber_of(m: MetricDef, row: IndustryMetric | None) -> tuple[str | None, str | None]:
    return (row.caliber_version if row is not None else None), m.caliber_version


def _latest_out(
    m: MetricDef, row: IndustryMetric | None, row_scope: str | None = None
) -> sc.MetricLatestOut:
    cal, cal_reg = _caliber_of(m, row)
    d = _pick(m, "name unit tier description")
    d.update(
        metric_key=m.key,
        caliber_version=cal,
        caliber_version_registered=cal_reg,
        scope_key=row_scope,
    )
    if row is not None:
        ao, aos, (miss, cov) = *_pit_as_of(row), _missing_info(row)
        d.update(_pick(row, "source freq period published_at"), value=_fv(row.value))
        d.update(as_of=ao, as_of_source=aos, missing_reason=miss, coverage=cov)
    return sc.MetricLatestOut.model_validate(d)


async def _build_metric_latest(
    db: AsyncSession, cfg: IndustryConfig, m: MetricDef, grouped: dict[str, Any], with_spark: bool
) -> sc.MetricLatestOut:
    row = _pick_latest(cfg, grouped, m.key)
    out = _latest_out(m, row, row.industry_key if row is not None else cfg.key)
    if row is None:
        return out
    if out.value is not None:
        lb = _DELTA_LABELS.get(row.freq, "环比")
        s2 = await _hist(db, cfg.key, m.key, 2, row.freq, row.source)
        if len(s2) < 2 or s2[-1].period != row.period or not s2[0].value:
            out.delta = sc.MetricDelta(pct=None, direction="flat", label=lb)
        else:
            pct = (float(cast(float, row.value)) - float(s2[0].value)) / float(s2[0].value) * 100
            d = "up" if pct > 0 else "down" if pct < 0 else "flat"
            out.delta = sc.MetricDelta(pct=round(pct, 2), direction=d, label=lb)
        if m.warn_bands:
            ordered = sorted(m.warn_bands, key=lambda b: (b.upper is None, b.upper or 0))
            if band := next((b for b in ordered if b.upper is None or out.value <= b.upper), None):
                out.warn, out.warn_severity = band.label, band.severity
    if with_spark and m.spark:
        sp = await _hist(db, cfg.key, m.key, SPARK_POINTS, row.freq, row.source)
        out.spark = [float(r.value) for r in sp if r.value is not None]
    return out


async def get_latest_metrics(
    db: AsyncSession, industry_key: str, group: str | None = None
) -> list[sc.MetricLatestOut]:
    cfg = _require_scope(industry_key)
    grouped = await repo.latest_rows_by_metric(db, [industry_key])
    ms = cfg.metrics if group is None else [m for m in cfg.metrics if m.group == group]
    return [await _build_metric_latest(db, cfg, m, grouped, group is None) for m in ms]


async def get_metric_history(
    db: AsyncSession,
    industry_key: str,
    metric_key: str,
    limit: int = 500,
    freq: str | None = None,
    source: str | None = None,
) -> sc.MetricHistoryOut:
    m = _require_metric(_require_scope(industry_key), metric_key)
    use_f = freq or m.freq
    rows = await _hist(db, industry_key, metric_key, limit, use_f, source)
    d = _pick(m, "name unit tier")
    d.update(metric_key=m.key, freq=use_f, points=[_point_out(r) for r in rows])
    return sc.MetricHistoryOut.model_validate(d)


async def get_latest_metrics_across_scopes(
    db: AsyncSession,
    scope_keys: list[str] | None = None,
    metric_keys: list[str] | None = None,
    as_of: date | None = None,
) -> list[sc.MetricLatestOut]:
    known = {cfg.key: cfg for cfg in get_all_industries()}
    if scope_keys is not None and not scope_keys:
        raise ValueError("scope_keys 不得为空列表：省略该参数才表示'全部 scope'")
    if scope_keys and (unknown := [k for k in scope_keys if k not in known]):
        raise UnknownIndustryError(f"Scope(s) {unknown} are not configured in registry")
    if metric_keys is not None and not metric_keys:
        raise ValueError("metric_keys 不得为空列表：省略该参数才表示'全部已登记指标'")
    if metric_keys:
        defs = []
        for k in metric_keys:
            if (found := reg.find_metric(k)) is None:
                raise UnknownMetricError(f"Metric '{k}' is not registered in registry")
            defs.append(found)
    else:
        scopes = known.values() if scope_keys is None else [known[k] for k in scope_keys]
        defs = [(cfg.key, m) for cfg in scopes for m in cfg.metrics]
    grouped = await repo.latest_rows_by_metric(db, scope_keys, as_of=as_of)
    outs = []
    for _, m in defs:
        rs = grouped.get(m.key, [])
        row = _pick_row(m, [r for r in rs if r.industry_key in scope_keys] if scope_keys else rs)
        outs.append(_latest_out(m, row, row.industry_key if row is not None else None))
    return outs


async def get_series(
    db: AsyncSession,
    scope_key: str,
    metric_key: str,
    range_key: str = SERIES_DEFAULT_RANGE,
    as_of: date | None = None,
) -> sc.MetricSeriesOut:
    if (parsed := parse_series_range(range_key)) is None:
        raise ValueError(f"Invalid series range: {range_key!r}")
    m, p_from = _require_metric(_require_scope(scope_key), metric_key), parsed.period_from()
    fetched = await repo.get_metric_window(
        db, scope_key, m.key, period_from=p_from, limit=parsed.limit, freq=m.freq, as_of=as_of
    )
    src = next((s for s in m.sources if s in {r.source for r in fetched}), None)
    rows = [r for r in fetched if r.source == src] if src is not None else []
    d = _pick(m, "name tier freq")
    d.update(scope_key=scope_key, metric_key=m.key, unit=m.unit or None, source=src)
    d.update(
        source_mismatch=src is None and bool(fetched), caliber_version_registered=m.caliber_version
    )
    d.update(caliber_version=rows[-1].caliber_version if rows else None, range=parsed.text)
    d.update(period_from=p_from, limit=parsed.limit, truncated=len(fetched) >= parsed.limit)
    d["points"] = [_point_out(r) for r in rows]
    return sc.MetricSeriesOut.model_validate(d)


# ── Companies / Industries / Dashboard ────────────────────────────────────
def _company_columns(cfg: IndustryConfig) -> list[sc.CompanyColumnOut]:
    cols = [sc.CompanyColumnOut(key=k, label=lb, numeric=n) for k, lb, n in _FIXED_COLS]
    for m in cfg.metrics:
        if m.group == "company":
            cols.append(
                sc.CompanyColumnOut(key=m.key, label=m.name, unit=m.unit or None, tier=m.tier)
            )
    return cols


async def get_industry_companies(db: AsyncSession, industry_key: str) -> sc.IndustryCompaniesOut:
    from app.services import market_service  # noqa: PLC0415

    cfg = _require_industry(industry_key)
    symbols = await market_service.list_symbols_by_industry_codes(cfg.sw_l3_codes)
    enriched = await market_service.get_stocks_enriched_by_symbols(db, symbols)
    grouped = await repo.latest_company_rows(db, cfg.key)
    c_defs = [m for m in cfg.metrics if m.group == "company"]
    rows = []
    for e in enriched:
        ms = {
            m.key: _fv(r.value) if (r := _pick_row(m, grouped.get((e.id, m.key), []))) else None
            for m in c_defs
        }
        d = _pick(e, "symbol name latest_price pe_ttm pb")
        d["total_mv_yi"] = round(e.total_mv / 1e4, 2) if e.total_mv is not None else None
        d.update(has_company_data=any(v is not None for v in ms.values()), metrics=ms)
        rows.append(sc.CompanyRowOut.model_validate(d))
    brief = sc.IndustryBriefOut.model_validate(_pick(cfg, "key name description sw_l3_codes"))
    return sc.IndustryCompaniesOut(industry=brief, columns=_company_columns(cfg), rows=rows)


async def list_industries(db: AsyncSession) -> list[sc.IndustrySummaryOut]:
    out: list[sc.IndustrySummaryOut] = []
    for cfg in get_industry_scopes():
        grouped = await repo.latest_rows_by_metric(db, [cfg.key])
        cov = {m.key: bool(grouped.get(m.key)) for m in cfg.metrics}
        periods = [r.period for rs in grouped.values() for r in rs]
        sig = await repo.latest_signal(db, cfg.key)
        d = _pick(cfg, "key name description sw_l3_codes")
        d.update(metric_total=len(cfg.metrics), metric_with_data=sum(cov.values()), coverage=cov)
        d.update(last_period=max(periods) if periods else None, phase=sig.phase if sig else None)
        st, sd = (sig.signal_type, sig.effective_date) if sig else (None, None)
        d.update(signal_type=st, signal_date=sd)
        out.append(sc.IndustrySummaryOut.model_validate(d))
    return out


def get_all_industries() -> list[IndustryConfig]:
    return list(reg.INDUSTRIES.values())


get_industry_scopes = reg.get_industry_scopes


def _signal_out(row: IndustrySignal) -> sc.SignalOut:
    pos = [p for p in (row.positions or []) if isinstance(p, dict) and "name" in p]
    d = _pick(row, "signal_type phase effective_date reason")
    return sc.SignalOut.model_validate({**d, "positions": pos})


async def get_dashboard(db: AsyncSession, cache: CacheClient, industry_key: str) -> sc.DashboardOut:
    cfg, ck = _require_industry(industry_key), f"industry:{industry_key}:dashboard"
    if (cached := await cache.get(ck)) is not None:
        return sc.DashboardOut(**cached)
    grouped = await repo.latest_rows_by_metric(db, [cfg.key])
    strip = [await _build_metric_latest(db, cfg, m, grouped, True) for m in cfg.strip_metrics]
    quick = [await _build_metric_latest(db, cfg, m, grouped, False) for m in cfg.quick_metrics]
    ra = await _hist(db, cfg.key, "hog_price", 36, "monthly")
    rb = await _hist(db, cfg.key, "industry_cost_avg", 36, "monthly")
    sow_rs = await _hist(db, cfg.key, "sow_inventory", 36, "monthly")
    b_map = {r.period: _fv(r.value) for r in rb}
    pa, sow_md = [r.period for r in ra], cfg.metric("sow_inventory")
    ref = repo.applicable_reference(await repo.list_reference_points(db, cfg.key, "sow_inventory"))
    ref_d = {**_pick(ref, "label note effective_from"), "value": float(ref.value)} if ref else None
    pvc_s = {"生猪均价": [_fv(r.value) for r in ra], "行业平均完全成本": [b_map.get(p) for p in pa]}
    sow_s = {sow_md.name if sow_md else "sow_inventory": [_fv(r.value) for r in sow_rs]}
    trends = {
        "price_vs_cost": {"periods": pa, "series": pvc_s},
        "sow_inventory": {
            "periods": [r.period for r in sow_rs],
            "series": sow_s,
            "reference": ref_d,
        },
    }
    sig = await repo.latest_signal(db, cfg.key) or await evaluate_and_store_signal(db, cfg)
    phases = [{**_pick(p, "key label desc"), "active": p.key == sig.phase} for p in cfg.phases]
    cyc = dict(phase=sig.phase, phase_index=cycle_engine.phase_index(cfg, sig.phase), phases=phases)
    cyc.update(reasons=[s for s in (sig.reason or "").split("；") if s], basis=sig.basis or {})
    sigs = [_signal_out(r) for r in await repo.list_signals(db, cfg.key, limit=10)]
    d: dict[str, Any] = dict(
        industry=_pick(cfg, "key name description sw_l3_codes"), as_of=date.today()
    )
    d.update(data_source=settings.industry_data_source, strip=strip, quick_view=quick)
    d.update(trends=trends, cycle=cyc, signal=_signal_out(sig), signal_history=sigs)
    d_out = sc.DashboardOut.model_validate(d)
    await cache.set(ck, d_out.model_dump(mode="json"), ttl=DASHBOARD_CACHE_TTL)
    return d_out


def _prepare_batch_rows(
    cfg: IndustryConfig, items: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    rows, skipped, rejected = [], [], []
    for it in items:
        m, src = cfg.metric(it["metric_key"]), it.get("source") or "manual"
        if m is None:
            skipped.append(it["metric_key"])
        elif src not in IMPORT_ALLOWED_SOURCES:
            rejected.append(f"{m.key}:{src}")
        else:
            r = _row(cfg.key, m, src, it.get("freq") or m.freq, it["period"], it["value"])
            r.update(stock_id=it.get("stock_id") or 0, unit=it.get("unit") or m.unit or None)
            r["published_at"] = it.get("published_at")
            r["caliber_version"] = it.get("caliber_version") or m.caliber_version
            rows.append(r)
    return rows, sorted(set(skipped)), sorted(set(rejected))


async def batch_upsert_metrics(
    db: AsyncSession,
    industry_key: str,
    items: list[dict[str, Any]],
    recompute_derived: bool = False,
) -> dict[str, Any]:
    cfg = _require_industry(industry_key)
    rows, skipped, rejected = _prepare_batch_rows(cfg, items)
    upserted = await repo.upsert_metrics(db, rows)
    derived = 0
    if recompute_derived:
        derived = await _compute_derived_metrics(db, cfg)
        await evaluate_and_store_signal(db, cfg)
    res: dict[str, Any] = {"upserted": upserted, "derived_upserted": derived}
    res.update(skipped_unknown_metric=skipped, skipped_invalid_source=rejected)
    return res
