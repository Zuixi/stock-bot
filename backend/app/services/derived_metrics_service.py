"""Derived market metrics converger: level-triggered daily reconciliation + downgrade guard."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import partial
from typing import Any, cast

from sqlalchemy import func, select, text

from app.core.database import async_session_factory, engine
from app.models.industry_research import IndustryMetric
from app.models.market_data import MarketSentimentDaily
from app.repositories import limit_up_repo
from app.services import _market_common as mc
from app.services import industry_registry as registry
from app.services._market_common import Db, OptDate, OptStr, Row, Rows, kv
from app.services.market_activity_service import upsert_metric_rows

logger = logging.getLogger(__name__)
_SH_TZ = mc.CN_TZ
CONVERGE_WINDOW_TRADING_DAYS, CONVERGE_MAX_LAG_TRADING_DAYS = 10, 60
ALERT_MIN_EFFECTIVE_WEIGHT = registry.COMPOSITE_PUBLISH_MIN_WEIGHT
BREADTH_WARMUP_DAYS, CONVERGE_LOCK_KEY, _GATE_ALERT_HOUR = 60, 20261016, 17
LEG_KEYS: tuple[str, ...] = ("breadth", "activity", "volatility", "capital_flows")
_W_COLS = (
    "metric_key source source_tier freq period unit extra published_at caliber_version".split()
)


def plan_leg_window(
    *, target: date, window_lo: date, latest: OptDate, always_rescan: bool = False
) -> tuple[date, date] | None:
    if latest is None:
        return (window_lo, target)
    if latest >= target:
        return (window_lo, target) if always_rescan else None
    return (min(latest, window_lo), target)


def lag_trading_days(trade_days: Sequence[date], *, latest: OptDate, target: date) -> int | None:
    return None if latest is None else sum(1 for d in trade_days if latest < d <= target)


@dataclass(frozen=True)
class LegSpec:
    key: str
    label: str
    metric_keys: tuple[str, ...]
    always_rescan: bool = False
    feeds_composite: bool = True


@dataclass
class LegOutcome:
    key: str
    label: str
    status: str
    window: tuple[date, date] | None = None
    latest_before: OptDate = None
    latest_after: OptDate = None
    rows_upserted: int = 0
    detail: Row = field(default_factory=dict)
    error: OptStr = None

    def as_dict(self) -> Row:
        return {k: v for k, v in mc.dc_dict(self).items() if k != "detail" or v}


def leg_specs() -> tuple[LegSpec, ...]:
    from app.services import capital_flows_service as cf
    from app.services import market_activity_service as act
    from app.services import market_sentiment_service as sent
    from app.services import volatility_derivatives_service as vol

    return (
        LegSpec("breadth", "S1.8 市场宽度与动量", sent.ALL_METRIC_KEYS),
        LegSpec("activity", "S1.9/S1.11 活跃度·杠杆·估值", act.INGEST_METRIC_KEYS),
        LegSpec("volatility", "S1.10 波动率与衍生品", vol.INGEST_METRIC_KEYS, always_rescan=True),
        LegSpec("capital_flows", "S1.7 资金流", cf.INGEST_METRIC_KEYS, feeds_composite=False),
    )


async def _latest_period(db: Db, metric_keys: Sequence[str]) -> OptDate:
    m = IndustryMetric
    q = mc.market_metric_stmt(m.metric_key, func.max(m.period), keys=metric_keys).group_by(
        m.metric_key
    )
    seen = {str(r[0]): cast("date", r[1]) for r in (await db.execute(q)).all()}
    return None if not seen or any(k not in seen for k in metric_keys) else min(seen.values())


def downgraded_rows(
    snap: Sequence[Mapping[str, Any]], cur: Mapping[tuple[str, date], float | None]
) -> Rows:
    return [
        dict(r) for r in snap if cur.get((str(r["metric_key"]), cast("date", r["period"]))) is None
    ]


async def load_window_rows(db: Db, metric_keys: Sequence[str], day_lo: date, day_hi: date) -> Rows:
    cols = [getattr(IndustryMetric, c) for c in (*_W_COLS, "value")]
    stmt = mc.market_metric_stmt(*cols, keys=metric_keys, day_lo=day_lo, day_hi=day_hi)
    return [
        mc.pick_attrs(
            r,
            _W_COLS,
            industry_key="market",
            stock_id=0,
            value=None if r.value is None else float(r.value),
        )
        for r in (await db.execute(stmt)).all()
    ]


async def restore_downgraded(
    db: Db,
    *,
    metric_keys: Sequence[str],
    day_lo: date,
    day_hi: date,
    snapshot: Sequence[Mapping[str, Any]],
) -> list[tuple[str, date]]:
    if not snapshot:
        return []
    after = await load_window_rows(db, metric_keys, day_lo, day_hi)
    cur = {(str(r["metric_key"]), cast("date", r["period"])): r["value"] for r in after}
    if not (restore := downgraded_rows(snapshot, cur)):
        return []
    await upsert_metric_rows(db, restore)
    await db.commit()
    restored = sorted((str(r["metric_key"]), cast("date", r["period"])) for r in restore)
    sample = [f"{k}@{d.isoformat()}" for k, d in restored[:10]]
    logger.warning("derived-metrics: 恢复 %d 个被改写为 NULL 的已有值：%s", len(restored), sample)
    return restored


async def _try_restore(
    db: Db, keys: Sequence[str], lo: date, hi: date, snap: Sequence[Mapping[str, Any]], tag: str
) -> tuple[list[tuple[str, date]], OptStr]:
    try:
        return await restore_downgraded(
            db, metric_keys=keys, day_lo=lo, day_hi=hi, snapshot=snap
        ), None
    except Exception as exc:  # noqa: BLE001
        await db.rollback()
        logger.exception("derived-metrics %s: downgrade restore failed", tag)
        return [], f"{type(exc).__name__}: {exc}"


async def _run_leg(key: str, db: Db, lo: date, hi: date) -> Row:
    if key == "breadth":
        from app.services import market_sentiment_service as s1

        st: Any = await s1.upsert_metric_range(db, lo, hi, warmup_days=BREADTH_WARMUP_DAYS)
        fld = "days_written"
    elif key == "activity":
        from app.services import market_activity_service as s2

        await s2.ingest_erp_pe(db, lo, hi)
        st, fld = await s2.upsert_metric_range(db, lo, hi), "quote_days"
    elif key == "volatility":
        from app.services import volatility_derivatives_service as s3

        st, fld = await s3.upsert_metric_range(db, lo, hi), "trade_days"
    else:
        from app.services import capital_flows_service as s4

        st, fld = await s4.upsert_capital_flows_range(db, lo, hi), "input_days"
    await db.commit()
    return {"rows_upserted": st.rows_upserted, fld: getattr(st, fld)}


_LEG_RUNNERS: dict[str, Callable[[Db, date, date], Awaitable[Row]]] = {
    k: partial(_run_leg, k) for k in LEG_KEYS
}

CONVERGE_EXCLUDED_KEYS: dict[str, str] = {
    "pe_csi300": "ERP PE 底座，由活跃度腿 ingest_erp_pe 顺带写入",
    "new_fund_share": "月频（§S1.12），日更收敛器不碰",
    "public_fund_equity_position": "周度第三方编制，仅背景展示、禁入信号链路",
    "industrial_capital_net_change": "金额抽取未落地（待接），不落行",
    "insider_net_change_daily": "dormant：per-stock 指标，暂无市场读面消费方",
    "northbound_holding_quarterly": "dormant：季度 per-stock 指标，暂无前端消费位",
}


def assert_market_keys_covered() -> None:
    registered = {m.key for m in registry.MARKET_SENTIMENT_METRICS_ALL}
    leg_keys: set[str] = set().union(*(s.metric_keys for s in leg_specs()))
    covered = {registry.COMPOSITE_METRIC_KEY} | leg_keys | set(CONVERGE_EXCLUDED_KEYS)
    if missing := sorted(registered - covered):
        raise RuntimeError(f"这些 market 指标既不在任何一条腿上，也没有豁免理由：{missing}")
    if stale := sorted(set(CONVERGE_EXCLUDED_KEYS) - registered):
        raise RuntimeError(f"CONVERGE_EXCLUDED_KEYS 里有已不存在的 key：{stale}")
    if both := sorted(set(CONVERGE_EXCLUDED_KEYS) & leg_keys):
        raise RuntimeError(f"key 既在豁免清单又被腿覆盖，两处声明必然漂移：{both}")


async def prerequisites_ready(db: Db, target: date) -> tuple[bool, Row]:
    from app.services import market_day_service

    md = await market_day_service.resolve_latest_complete_day(db)
    q_ok = md is not None and md.day >= target and md.quality != "partial"
    m = MarketSentimentDaily
    sent = int(
        (
            await db.execute(select(func.count()).select_from(m).where(m.trade_date == target))
        ).scalar()
        or 0
    )
    k = "quotes_latest_complete quotes_quality quotes_ok sentiment_daily_rows_at_target"
    v = (None if md is None else md.day.isoformat(), None if md is None else md.quality, q_ok, sent)
    return (q_ok and sent > 0), kv(k, v)


@dataclass
class ConvergeResult:
    status: str
    target: OptDate = None
    window: tuple[date, date] | None = None
    legs: list[LegOutcome] = field(default_factory=list)
    composite: Row | None = None
    alerts: list[str] = field(default_factory=list)
    detail: Row = field(default_factory=dict)

    def as_dict(self) -> Row:
        d = mc.dc_dict(self, legs=[leg.as_dict() for leg in self.legs])
        return {k: v for k, v in d.items() if k != "detail" or v}


def _now_sh() -> datetime:
    return datetime.now(_SH_TZ)


def _after_gate_alert_hour() -> bool:
    return _now_sh().hour >= _GATE_ALERT_HOUR


async def _recent_trade_days(db: Db, *, as_of: date, limit: int) -> list[date]:
    return await limit_up_repo.list_recent_trade_dates(db, as_of=as_of, limit=limit)


async def _converge_inner(
    db: Db, *, target: OptDate, legs_filter: Sequence[str] | None, window: int
) -> ConvergeResult:
    if legs_filter is not None and (unknown := sorted(set(legs_filter) - set(LEG_KEYS))):
        raise ValueError(f"未知的腿：{unknown}（可选 {list(LEG_KEYS)}）")
    if target is None:
        win_days = await _recent_trade_days(db, as_of=date(2999, 12, 31), limit=window)
        if not win_days:
            return ConvergeResult(status="no_target", detail={"reason": "daily_quotes 为空"})
        target, win_lo = win_days[-1], win_days[0]
    else:
        win_days = await _recent_trade_days(db, as_of=target, limit=window)
        win_lo = win_days[0] if win_days else target
    lag_days = await _recent_trade_days(db, as_of=target, limit=CONVERGE_MAX_LAG_TRADING_DAYS + 1)

    res = ConvergeResult(status="ok", target=target, window=(win_lo, target))
    ready, gate_detail = await prerequisites_ready(db, target)
    res.detail["prerequisites"] = gate_detail
    if not ready:
        res.status = "gated"
        if _after_gate_alert_hour():
            res.alerts.append(f"prerequisites_not_ready_at_{target.isoformat()}")
        logger.info("derived-metrics gated: target=%s detail=%s", target, gate_detail)
        return res

    specs = [s for s in leg_specs() if legs_filter is None or s.key in set(legs_filter)]
    outcomes: dict[str, LegOutcome] = {}
    for spec in specs:
        out = await _converge_leg(db, spec, target, win_days, lag_days)
        outcomes[spec.key] = out
        res.legs.append(out)
        if blocked := int(out.detail.get("value_downgrade_blocked") or 0):
            res.alerts.append(f"value_downgrade_blocked:{spec.key}={blocked}")
        if out.detail.get("downgrade_restore_error"):
            res.alerts.append(f"value_downgrade_restore_failed:{spec.key}")

    comp_out, comp_alert = await _converge_composite(db, target, win_lo, specs, outcomes)
    res.composite = comp_out
    if comp_alert:
        res.alerts.append(comp_alert)
    if failed := sorted(o.key for o in res.legs if o.status == "failed"):
        res.status = "converged_with_gaps"
        res.alerts.append(f"legs_failed:{','.join(failed)}")
    return res


async def _converge_leg(
    db: Db, spec: LegSpec, target: date, win_days: Sequence[date], lag_days: Sequence[date]
) -> LegOutcome:
    lat0 = await _latest_period(db, spec.metric_keys)
    lag = lag_trading_days(lag_days, latest=lat0, target=target)
    wlo = win_days[0] if win_days else target
    plan = plan_leg_window(
        target=target, window_lo=wlo, latest=lat0, always_rescan=spec.always_rescan
    )
    out = LegOutcome(
        spec.key, spec.label, "caught_up", latest_before=lat0, detail={"lag_trading_days": lag}
    )
    if plan is None:
        out.latest_after = lat0
        return out
    if lag is not None and lag > CONVERGE_MAX_LAG_TRADING_DAYS:
        out.status, out.error = (
            "failed",
            f"落后 {lag} 个交易日 > 上限 {CONVERGE_MAX_LAG_TRADING_DAYS}：请用手工入口回补",
        )
        return out

    lo, hi = out.window = plan
    snap = [
        r for r in await load_window_rows(db, spec.metric_keys, lo, hi) if r["value"] is not None
    ]
    try:
        detail = await _LEG_RUNNERS[spec.key](db, lo, hi)
    except Exception as exc:  # noqa: BLE001
        await db.rollback()
        out.status, out.error = "failed", f"{type(exc).__name__}: {exc}"
        logger.exception("derived-metrics leg %s failed window=[%s, %s]", spec.key, lo, hi)
        return out
    out.status, out.rows_upserted = "ok", int(detail.get("rows_upserted", 0))
    out.detail.update(detail)
    rest, err = await _try_restore(db, spec.metric_keys, lo, hi, snap, f"leg {spec.key}")
    if err:
        out.detail["downgrade_restore_error"] = err
    if rest:
        out.detail["value_downgrade_blocked"] = len(rest)
    out.latest_after = await _latest_period(db, spec.metric_keys)
    out.detail["lag_trading_days_after"] = lag_trading_days(
        lag_days, latest=out.latest_after, target=target
    )
    return out


_COMP_ATTRS = ("rows_upserted", "value_days", "null_days", "days_below_publish_weight")
_COMP_TAIL = (
    "value_at_target effective_weight_at_target legs_at_target "
    "missing_reason_at_target value_downgrade_blocked"
)


async def _converge_composite(
    db: Db, target: date, win_lo: date, specs: Sequence[LegSpec], outcomes: dict[str, LegOutcome]
) -> tuple[Row, OptStr]:
    from app.services import market_sentiment_composite_service as comp

    comp_out: Row = {"status": "skipped"}
    if not (feeders := [s for s in specs if s.feeds_composite]):
        comp_out["reason"] = "本轮未选中任何喂 composite 的腿"
        return comp_out, None
    lagging = sorted(
        s.key
        for s in feeders
        if (o := outcomes.get(s.key)) is None
        or o.status == "failed"
        or (o.latest_after or date.min) < target
    )
    if lagging:
        comp_out["reason"] = f"喂 composite 的腿尚未追平 {target}: {lagging}"
        return comp_out, (
            f"composite_lagging_legs:{','.join(lagging)}" if _after_gate_alert_hour() else None
        )

    mk = (comp.METRIC_KEY,)
    snap = [r for r in await load_window_rows(db, mk, win_lo, target) if r["value"] is not None]
    win_iso = [win_lo.isoformat(), target.isoformat()]
    try:
        st = await comp.upsert_composite_range(db, day_lo=win_lo, day_hi=target)
        await db.commit()
    except Exception as exc:  # noqa: BLE001
        await db.rollback()
        logger.exception("derived-metrics composite failed window=[%s, %s]", win_lo, target)
        return {
            "status": "failed",
            "window": win_iso,
            "error": f"{type(exc).__name__}: {exc}",
        }, "composite_failed"

    rest, err = await _try_restore(db, mk, win_lo, target, snap, "composite")
    if err:
        comp_out["downgrade_restore_error"] = err
    row = await comp.get_metric_row_at(db, target)
    ex = dict(getattr(row, "extra", None) or {})
    w, parts = comp.effective_weight(ex), ex.get("participants")
    val_t = None if row is None or row.value is None else float(row.value)
    n_legs = len(parts) if isinstance(parts, list) else None
    comp_out.update(status="ok", window=win_iso, **mc.pick_attrs(st, _COMP_ATTRS))
    comp_out.update(kv(_COMP_TAIL, (val_t, w, n_legs, ex.get("missing_reason"), len(rest))))
    if rest:
        return comp_out, f"composite_value_downgrade_blocked:{len(rest)}"
    if w is not None and w < ALERT_MIN_EFFECTIVE_WEIGHT:
        return comp_out, f"composite_below_publish_weight:{w}"
    return comp_out, None


async def converge(
    *,
    target: OptDate = None,
    legs: Sequence[str] | None = None,
    window: int = CONVERGE_WINDOW_TRADING_DAYS,
    alert_job_id: OptStr = None,
) -> Row:
    got_lock, conn, lk = False, None, {"k": CONVERGE_LOCK_KEY}
    try:
        conn = await engine.connect()
        got_lock = bool((await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), lk)).scalar())
        if not got_lock:
            return ConvergeResult(status="locked").as_dict()
        async with async_session_factory() as session:
            result = await _converge_inner(session, target=target, legs_filter=legs, window=window)
            if result.status == "ok":
                try:
                    from app.core.redis import CacheClient, get_redis_pool
                    from app.services import sentiment_workbench_service as sw_svc

                    cache = CacheClient(await get_redis_pool())
                    await sw_svc.prewarm_sentiment_workbench(session, cache)
                except Exception:  # noqa: BLE001
                    logger.warning("derived-metrics: sentiment prewarm skipped", exc_info=True)
    finally:
        if conn is not None:
            if got_lock:
                try:
                    await conn.execute(text("SELECT pg_advisory_unlock(:k)"), lk)
                except Exception:  # noqa: BLE001
                    logger.warning("derived-metrics: advisory unlock failed", exc_info=True)
            await conn.close()
    payload = result.as_dict()
    if alert_job_id and result.alerts:
        from app.services import job_alert_service

        await job_alert_service.record_job_failure(alert_job_id, "; ".join(result.alerts)[:500])
    return payload


async def leg_lag_report(db: Db) -> Row:
    probe = await _recent_trade_days(
        db, as_of=date(2999, 12, 31), limit=CONVERGE_MAX_LAG_TRADING_DAYS + 1
    )
    if not probe:
        return {"target": None, "legs": []}
    target, legs = probe[-1], []
    for s in leg_specs():
        lat = await _latest_period(db, s.metric_keys)
        lag = lag_trading_days(probe, latest=lat, target=target)
        v = (s.key, s.label, mc.iso_or_none(lat), lag, s.feeds_composite)
        legs.append(kv("key label latest lag_trading_days feeds_composite", v))
    return {"target": target.isoformat(), "checked_at": _now_sh().isoformat(), "legs": legs}
