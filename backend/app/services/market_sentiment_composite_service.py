"""§S1.13 market sentiment composite index: calculation, publish gate, upsert, and hero read."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any, cast

from sqlalchemy import func

from app.core.database import async_session_factory
from app.models.industry_research import IndustryMetric
from app.repositories import industry_metric_repo
from app.schemas.limit_up import MIN_PERCENTILE_SAMPLES
from app.services import _market_common as mc
from app.services import industry_registry as registry
from app.services._market_common import Cache, Db, OptDate, OptFloat, OptStr, Row, Rows, kv
from app.services.indicators import percentile_rank
from app.services.market_activity_service import upsert_metric_rows

logger = logging.getLogger(__name__)

METRIC_KEY = registry.COMPOSITE_METRIC_KEY
SOURCE, CALIBER_VERSION = registry.COMPOSITE_SOURCE, registry.COMPOSITE_CALIBER_VERSION
UNIT, FREQ, TIER = "分", "daily", registry.TIER_DERIVED
CONSTITUENTS = registry.COMPOSITE_CONSTITUENTS
CONSTITUENT_KEYS: tuple[str, ...] = tuple(c.metric_key for c in CONSTITUENTS)
WEIGHT_BY_KEY: dict[str, float] = {c.metric_key: c.weight for c in CONSTITUENTS}
DIRECTION_BY_KEY: dict[str, int] = {c.metric_key: c.direction for c in CONSTITUENTS}
PUBLISH_MIN_WEIGHT: float = registry.COMPOSITE_PUBLISH_MIN_WEIGHT

CONSTITUENT_REASONS: dict[str, str] = {
    "ok": "当日有值且窗口有效样本 >= min_samples ⇒ 参与合成",
    "no_row_today": "当日该成分在 industry_metrics 无行（源侧未更新或未回补）",
    "value_missing": "当日该成分有行但 value 为 NULL（缺数，不是 0）",
    "window_below_min_samples": "窗口内有效样本 < min_samples ⇒ 不产出分位",
}

COMPOSITE_HISTORY_WINDOW, COMPOSITE_READ_LIMIT = 1260, 8000
COMPOSITE_HERO_CACHE_KEY, COMPOSITE_HERO_TTL = "market:sentiment:composite:hero:v1", 120
COMPOSITE_PROVISIONAL_WINDOW_TRADING_DAYS = 10
_DETAIL_KEYS = "value direction percentile weight_configured weight_effective participated reason"
_EXTRA_STATIC: Row = {
    "method": "rolling_percentile_weighted_sum",
    "method_version": CALIBER_VERSION,
    "renormalization": registry.COMPOSITE_RENORMALIZATION,
    "percentile_scale": "0-1（nearest-rank / 无插值 / 只用有效样本）",
    "value_definition": "value = 100 × Σ_(i∈参与集) w'_i × p_i，w'_i = w_i / Σ_(j∈参与集) w_j",
    "value_scale": "0-100（50 ≈ 历史中位）",
    "pit_basis": "max_constituent_published_at",
}
_EXTRA_DYN_KEYS = (
    "percentile_window percentile_min_samples min_participants min_effective_weight "
    "n_constituents n_participants participants effective_weights effective_weight_sum "
    "coverage constituents latest_constituent"
)
_HERO_KEYS = (
    "as_of value window sample_count percentile insufficient_history legs leg_count "
    "total_legs effective_weight min_effective_weight caliber_version expected_as_of "
    "lag_trading_days stale provisional latest_withheld"
)
_WITHHELD_KEYS = (
    "as_of leg_count total_legs effective_weight min_effective_weight missing missing_reason"
)


class CompositeSourceError(RuntimeError):
    """Raised when no composite days can be produced for the requested window."""


@dataclass(frozen=True)
class ConstituentObservation:
    period: date
    value: OptFloat
    published_at: Any


@dataclass(frozen=True)
class CompositeDay:
    period: date
    value: OptFloat
    missing_reason: OptStr
    published_at: Any
    extra: Row


@dataclass(frozen=True)
class BackfillStats:
    period_lo: OptDate
    period_hi: OptDate
    rows_upserted: int
    value_days: int
    null_days: int
    missing_reasons: dict[str, int]
    participating_days: dict[str, int]
    eras: Rows
    rows_dropped_other_caliber: dict[str, int]
    sources: dict[str, str]
    days_below_publish_weight: int = 0

    def as_dict(self) -> Row:
        return mc.dc_dict(
            self,
            metric_key=METRIC_KEY,
            caliber_version=CALIBER_VERSION,
            publish_min_weight=PUBLISH_MIN_WEIGHT,
        )


@dataclass
class CompositeCoverage:
    period_from: OptDate = None
    period_to: OptDate = None
    rows: int = 0
    value_days: int = 0
    null_days: int = 0
    missing_reasons: dict[str, int] = field(default_factory=dict)
    first_value_day: OptDate = None
    last_value_day: OptDate = None
    participating_days: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> Row:
        return mc.dc_dict(self, metric_key=METRIC_KEY)


def constituent_percentiles(
    observations: Sequence[ConstituentObservation],
    *,
    direction: int,
    window: int = registry.COMPOSITE_PERCENTILE_WINDOW,
    min_samples: int = registry.COMPOSITE_PERCENTILE_MIN_SAMPLES,
) -> dict[date, float]:
    ordered = sorted(observations, key=lambda o: o.period)
    periods = [o.period for o in ordered]
    if len(set(periods)) != len(periods):
        raise ValueError("同一成分的观测出现重复 period")
    vals = [None if o.value is None else float(o.value) * direction for o in ordered]
    ranks = percentile_rank(vals, window, min_samples=min_samples)
    return {p: r for p, r in zip(periods, ranks, strict=True) if r is not None}


def compose_series(
    observations: Mapping[str, Sequence[ConstituentObservation]],
    *,
    day_lo: OptDate = None,
    day_hi: OptDate = None,
    constituents: Iterable[registry.CompositeConstituent] = CONSTITUENTS,
    window: int = registry.COMPOSITE_PERCENTILE_WINDOW,
    min_samples: int = registry.COMPOSITE_PERCENTILE_MIN_SAMPLES,
    min_participants: int = registry.COMPOSITE_MIN_PARTICIPANTS,
    min_effective_weight: float = registry.COMPOSITE_MIN_EFFECTIVE_WEIGHT,
) -> list[CompositeDay]:
    specs = list(constituents)
    w_of = {s.metric_key: s.weight for s in specs}
    pct_by = {
        s.metric_key: constituent_percentiles(
            observations.get(s.metric_key, ()),
            direction=s.direction,
            window=window,
            min_samples=min_samples,
        )
        for s in specs
    }
    by_key = {
        s.metric_key: {o.period: o for o in observations.get(s.metric_key, ())} for s in specs
    }
    cal = sorted(
        {
            o.period
            for s in specs
            for o in observations.get(s.metric_key, ())
            if o.value is not None
            and (day_lo is None or o.period >= day_lo)
            and (day_hi is None or o.period <= day_hi)
        }
    )

    out: list[CompositeDay] = []
    for day in cal:
        detail, parts, pubs = {}, [], []
        for s in specs:
            k = s.metric_key
            obs, pct = by_key[k].get(day), pct_by[k].get(day)
            if obs is None:
                rsn = "no_row_today"
            elif obs.value is None:
                rsn = "value_missing"
            elif pct is None:
                rsn = "window_below_min_samples"
            else:
                rsn = "ok"
                parts.append(k)
            if obs is not None:
                if obs.published_at is None:
                    raise RuntimeError(f"成分 {k} 在 {day} 缺 published_at —— 不得回退 period")
                pubs.append((obs.published_at, k))
            ov = None if obs is None or obs.value is None else float(obs.value)
            detail[k] = kv(_DETAIL_KEYS, (ov, s.direction, pct, s.weight, None, rsn == "ok", rsn))
        if not pubs:
            raise RuntimeError("当日没有任何成分行 —— 合成日历构造有 bug")
        lat_at, lat_k = max(pubs, key=lambda item: item[0])
        w_sum = sum(w_of[k] for k in parts)
        eff = {k: w_of[k] / w_sum for k in parts} if w_sum > 0 else {}
        for k, w in eff.items():
            detail[k]["weight_effective"] = w

        miss: OptStr = None
        val: OptFloat = None
        if len(parts) < min_participants:
            miss = "insufficient_participants"
        elif w_sum < min_effective_weight:
            miss = "insufficient_effective_weight"
        else:
            val = round(100.0 * sum(eff[k] * pct_by[k][day] for k in parts), 4)

        lat_c = {"metric_key": lat_k, "published_at": lat_at.isoformat()}
        v1 = (window, min_samples, min_participants, min_effective_weight, len(specs), len(parts))
        v2 = (parts, eff, round(w_sum, 6), round(len(parts) / len(specs), 6), detail, lat_c)
        extra = {**_EXTRA_STATIC, **kv(_EXTRA_DYN_KEYS, (*v1, *v2))}
        if miss:
            extra["missing_reason"] = miss
        out.append(CompositeDay(day, val, miss, lat_at, extra))
    return out


_ERA_KEYS = "signature from to days participants effective_weights effective_weight_sum"


def participant_eras(days: Sequence[CompositeDay]) -> Rows:
    eras: Rows = []
    for d in days:
        if d.value is None:
            continue
        ks, iso = tuple(sorted(d.extra["participants"])), d.period.isoformat()
        if eras and eras[-1]["signature"] == ks:
            eras[-1]["to"], eras[-1]["days"] = iso, eras[-1]["days"] + 1
        else:
            ew, ews = dict(d.extra["effective_weights"]), d.extra["effective_weight_sum"]
            eras.append(kv(_ERA_KEYS, (ks, iso, iso, 1, list(ks), ew, ews)))
    return eras


def composite_stats(days: Sequence[CompositeDay], rows_upserted: int) -> BackfillStats:
    v_days = sum(1 for d in days if d.value is not None)
    rsns: dict[str, int] = {}
    part = dict.fromkeys(CONSTITUENT_KEYS, 0)
    for d in days:
        if d.missing_reason:
            rsns[d.missing_reason] = rsns.get(d.missing_reason, 0) + 1
        for k in d.extra["participants"]:
            part[k] = part.get(k, 0) + 1
    p0, p1 = (days[0].period, days[-1].period) if days else (None, None)
    kept, sr = {k: v for k, v in part.items() if v}, dict(sorted(rsns.items()))
    eras, srcs = participant_eras(days), {METRIC_KEY: SOURCE}
    return BackfillStats(
        p0, p1, rows_upserted, v_days, len(days) - v_days, sr, kept, eras, {}, srcs
    )


def _extra_float(extra: Mapping[str, Any], key: str) -> OptFloat:
    v = extra.get(key)
    return None if isinstance(v, bool) or not isinstance(v, (int, float)) else float(v)


def effective_weight(extra: Mapping[str, Any]) -> OptFloat:
    return _extra_float(extra, "effective_weight_sum")


def is_publishable(day: CompositeDay, *, min_weight: float = PUBLISH_MIN_WEIGHT) -> bool:
    w = effective_weight(day.extra)
    return w is not None and w >= min_weight


def apply_publish_gate(
    days: Sequence[CompositeDay], *, min_weight: float = PUBLISH_MIN_WEIGHT
) -> list[CompositeDay]:
    out: list[CompositeDay] = []
    for d in days:
        if d.value is None or is_publishable(d, min_weight=min_weight):
            out.append(d)
        else:
            ex = {
                **d.extra,
                "missing_reason": "below_publish_weight",
                "publish_min_weight": min_weight,
                "withheld_value": d.value,
            }
            out.append(CompositeDay(d.period, None, "below_publish_weight", d.published_at, ex))
    return out


def below_publish_weight_days(
    days: Sequence[CompositeDay], *, min_weight: float = PUBLISH_MIN_WEIGHT
) -> int:
    return sum(
        1 for d in days if d.value is not None and not is_publishable(d, min_weight=min_weight)
    )


def _row(day: CompositeDay) -> Row:
    mv = mc.MetricValue(METRIC_KEY, day.value, day.missing_reason, day.extra)
    return mc.metric_row(
        day.period, mv, SOURCE, TIER, UNIT, day.published_at, CALIBER_VERSION, FREQ
    )


def declared_caliber(metric_key: str) -> OptStr:
    _, m = registry.find_metric(metric_key) or (None, None)
    return m.caliber_version if m is not None else None


async def load_constituent_observations(
    db: Db, *, metric_keys: Sequence[str] = CONSTITUENT_KEYS
) -> tuple[dict[str, list[ConstituentObservation]], dict[str, int]]:
    m = IndustryMetric
    q = mc.market_metric_stmt(
        m.metric_key, m.period, m.value, m.published_at, m.caliber_version, keys=metric_keys
    )
    dropped: dict[str, int] = {}
    out: dict[str, list[ConstituentObservation]] = {k: [] for k in metric_keys}
    for r in (await db.execute(q.order_by(m.metric_key, m.period))).all():
        want = declared_caliber(r.metric_key)
        if want is not None and r.caliber_version != want:
            dropped[r.metric_key] = dropped.get(r.metric_key, 0) + 1
            continue
        obs = ConstituentObservation(
            r.period, None if r.value is None else float(r.value), r.published_at
        )
        out.setdefault(r.metric_key, []).append(obs)
    return out, dropped


async def upsert_composite_range(
    db: Db,
    *,
    day_lo: OptDate = None,
    day_hi: OptDate = None,
    observations: Mapping[str, Sequence[ConstituentObservation]] | None = None,
    dropped_other_caliber: dict[str, int] | None = None,
) -> BackfillStats:
    obs, dropped = (
        await load_constituent_observations(db)
        if observations is None
        else (observations, dict(dropped_other_caliber or {}))
    )
    days = compose_series(obs, day_lo=day_lo, day_hi=day_hi)
    if not days:
        raise CompositeSourceError(f"§S1.13 在 [{day_lo}, {day_hi}] 一个合成日都没产出")
    stats = composite_stats(days, 0)
    up = await upsert_metric_rows(db, [_row(d) for d in apply_publish_gate(days)])
    dr, below = dict(sorted(dropped.items())), below_publish_weight_days(days)
    return replace(
        stats, rows_upserted=up, rows_dropped_other_caliber=dr, days_below_publish_weight=below
    )


async def backfill_composite(
    db: Db, *, day_hi: OptDate = None, lookback_days: int | None = None
) -> BackfillStats:
    if day_hi is None:
        q = mc.market_metric_stmt(func.max(IndustryMetric.period), keys=CONSTITUENT_KEYS)
        day_hi = (await db.execute(q)).scalar_one()
    if day_hi is None:
        raise CompositeSourceError("成分表里一行都没有 —— 没有可合成的底座")
    day_lo = None if lookback_days is None else day_hi - timedelta(days=lookback_days)
    stats = await upsert_composite_range(db, day_lo=day_lo, day_hi=day_hi)
    await db.commit()
    return stats


async def composite_coverage(
    db: Db, *, day_lo: OptDate = None, day_hi: OptDate = None
) -> CompositeCoverage:
    m = IndustryMetric
    cols = (
        m.period,
        m.value,
        m.extra["missing_reason"].astext.label("reason"),
        m.extra["participants"].label("participants"),
    )
    q = mc.market_metric_stmt(*cols, keys=(METRIC_KEY,), day_lo=day_lo, day_hi=day_hi).order_by(
        m.period
    )
    out, part = CompositeCoverage(), dict.fromkeys(CONSTITUENT_KEYS, 0)
    for r in (await db.execute(q)).all():
        out.rows += 1
        out.period_from, out.period_to = out.period_from or r.period, r.period
        if r.value is None:
            out.null_days += 1
            rsn = r.reason or "unlabelled"
            out.missing_reasons[rsn] = out.missing_reasons.get(rsn, 0) + 1
        else:
            out.value_days += 1
            out.first_value_day, out.last_value_day = out.first_value_day or r.period, r.period
        for k in r.participants or []:
            part[k] = part.get(k, 0) + 1
    out.participating_days = {k: v for k, v in part.items() if v}
    out.missing_reasons = dict(sorted(out.missing_reasons.items()))
    return out


def composite_is_provisional(
    participants: Sequence[str] | None,
    *,
    lag_trading_days: int | None,
    window: int = COMPOSITE_PROVISIONAL_WINDOW_TRADING_DAYS,
) -> bool | None:
    if participants is None or lag_trading_days is None:
        return None
    return (
        bool(registry.COMPOSITE_LATE_ARRIVAL_KEYS - set(participants)) and lag_trading_days < window
    )


def composite_percentile(
    values: Sequence[float],
    window: int = COMPOSITE_HISTORY_WINDOW,
    *,
    min_samples: int = MIN_PERCENTILE_SAMPLES,
) -> tuple[int, OptFloat]:
    samples = values[-window:] if window > 0 else []
    n = len(samples)
    if n < min_samples:
        return n, None
    cur = samples[-1]
    return n, round(100.0 * sum(1 for v in samples if v <= cur) / n, 2)


def select_latest_publishable_index(
    rows: Sequence[Any], *, min_weight: float = PUBLISH_MIN_WEIGHT
) -> int | None:
    for idx in range(len(rows) - 1, -1, -1):
        w = effective_weight(getattr(rows[idx], "extra", None) or {})
        if w is not None and w >= min_weight:
            return idx
    return None


def _withheld_payload(row: Any, *, min_weight: float) -> Row:
    ex: Mapping[str, Any] = dict(getattr(row, "extra", None) or {})
    rp, rc = ex.get("participants"), ex.get("constituents")
    parts = [str(k) for k in rp] if isinstance(rp, list) else None
    cons = rc if isinstance(rc, dict) else {}
    missing = None

    def _rsn(k: str) -> OptStr:
        ce = cons.get(k)
        return (
            ce.get("reason") if isinstance(ce, dict) and isinstance(ce.get("reason"), str) else None
        )

    if parts is not None:
        joined = set(parts)
        mk = "key weight late_arrival reason"
        missing = [
            kv(mk, (c.metric_key, c.weight, bool(c.late_arrival), _rsn(c.metric_key)))
            for c in registry.COMPOSITE_CONSTITUENTS
            if c.metric_key not in joined
        ]
    rt, mr = ex.get("n_constituents"), ex.get("missing_reason")
    tot = (
        int(rt)
        if isinstance(rt, int) and not isinstance(rt, bool)
        else len(registry.COMPOSITE_CONSTITUENTS)
    )
    ew, rsn = _extra_float(ex, "effective_weight_sum"), (mr if isinstance(mr, str) else None)
    return kv(
        _WITHHELD_KEYS,
        (row.period, 0 if parts is None else len(parts), tot, ew, min_weight, missing, rsn),
    )


def composite_hero_payload(
    rows: Sequence[Any],
    *,
    window: int = COMPOSITE_HISTORY_WINDOW,
    min_weight: float = PUBLISH_MIN_WEIGHT,
    expected_as_of: OptDate = None,
    lag_trading_days: int | None = None,
) -> Row:
    idx = select_latest_publishable_index(rows, min_weight=min_weight)
    lat = None if idx is None else rows[idx]
    series = list(rows[: idx + 1]) if idx is not None else []
    n_s, pct = composite_percentile([float(r.value) for r in series if r.value is not None], window)
    if lat is None or lat.value is None:
        pct = None
    ex: Mapping[str, Any] = dict(getattr(lat, "extra", None) or {})
    legs = [str(k) for k in raw] if isinstance(raw := ex.get("participants"), list) else None
    tl = ex.get("n_constituents")
    tot_l = int(tl) if isinstance(tl, int) and not isinstance(tl, bool) else 0
    wh = (
        _withheld_payload(rows[-1], min_weight=min_weight)
        if rows and (idx is None or idx < len(rows) - 1)
        else None
    )
    v1 = (
        None if lat is None else lat.period,
        None if lat is None or lat.value is None else float(lat.value),
    )
    v2 = (
        window,
        n_s,
        pct,
        n_s < MIN_PERCENTILE_SAMPLES,
        legs,
        0 if legs is None else len(legs),
        tot_l,
    )
    ew, mew = _extra_float(ex, "effective_weight_sum"), _extra_float(ex, "min_effective_weight")
    cv = None if lat is None else lat.caliber_version
    st = None if lag_trading_days is None else lag_trading_days > 0
    prov = composite_is_provisional(legs, lag_trading_days=lag_trading_days)
    return kv(_HERO_KEYS, (*v1, *v2, ew, mew, cv, expected_as_of, lag_trading_days, st, prov, wh))


async def get_composite_hero(*, cache: Cache = None) -> Row:
    from app.services import market_day_service

    if cache is not None and isinstance(hit := await cache.get(COMPOSITE_HERO_CACHE_KEY), dict):
        return cast(Row, hit)
    async with async_session_factory() as db:
        rows = await industry_metric_repo.get_metric_history(
            db, "market", METRIC_KEY, limit=COMPOSITE_READ_LIMIT
        )
    exp_as_of, lag_days = None, None
    try:
        idx = select_latest_publishable_index(rows)
        exp_as_of, lag_days, _ = await market_day_service.resolve_expected_day_details(
            cache, as_of=None if idx is None else rows[idx].period
        )
    except Exception:  # noqa: BLE001
        logger.warning("composite hero: freshness unavailable", exc_info=True)
    payload = composite_hero_payload(rows, expected_as_of=exp_as_of, lag_trading_days=lag_days)
    if cache is not None:
        await cache.set(COMPOSITE_HERO_CACHE_KEY, payload, ttl=COMPOSITE_HERO_TTL)
    return payload


async def get_metric_row_at(db: Db, day: date) -> IndustryMetric | None:
    q = mc.market_metric_stmt(IndustryMetric, keys=(METRIC_KEY,)).where(
        IndustryMetric.period == day
    )
    return (await db.execute(q.execution_options(populate_existing=True))).scalars().first()


async def is_composite_published(db: Db, day: date) -> bool:
    row = await get_metric_row_at(db, day)
    return row is not None and row.value is not None
