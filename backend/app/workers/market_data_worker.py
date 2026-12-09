"""Market-data ingestion worker (manual trigger via /tasks/fetch-market-data)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any, get_args

from app.core.database import async_session_factory
from app.schemas.task import MarketDataJobType
from app.workers.base_worker import BaseWorker, parse_date

_KNOWN_TYPES: frozenset[str] = frozenset(get_args(MarketDataJobType))


def _opt_date(v: Any) -> date | None:
    from app.services.market_data_service import _d

    return _d(str(v)) if v else None


def _opt_legs(v: Any) -> list[str] | None:
    if v in (None, ""):
        return None
    if isinstance(v, str):
        return [p.strip() for p in v.split(",") if p.strip()] or None
    if isinstance(v, (list, tuple)):
        return [str(p).strip() for p in v if str(p).strip()] or None
    raise ValueError(f"legs 参数类型不支持：{type(v).__name__}")


def _opt_target(v: Any) -> date | None:
    if v in (None, ""):
        return None
    if (d := parse_date(raw := str(v).strip())) is None:
        raise ValueError(f"target 无法解析为日期（要 YYYY-MM-DD 或 YYYYMMDD）：{raw!r}")
    return d


async def _run(job: str, p: dict[str, Any]) -> dict[str, Any]:
    from app.services import (
        announcement_service as anns,
    )
    from app.services import (
        concept_service as cs,
    )
    from app.services import (
        job_alert_service as jas,
    )
    from app.services import (
        limit_up_service as lus,
    )
    from app.services import (
        market_data_service as mds,
    )
    from app.services import (
        market_day_service as mday,
    )

    td = lambda: _opt_date(p.get("trade_date"))  # noqa: E731
    days = lambda d: int(p.get("days", d) or d)  # noqa: E731
    simple: dict[str, Any] = {
        "global_index_daily": mds.ingest_global_index_daily,
        "backfill_global_index": lambda db: mds.backfill_global_index_history(
            db, years=int(p.get("years", 2))
        ),
        "sector_moneyflow": mds.ingest_sector_moneyflow,
        "northbound": lambda db: mds.ingest_northbound(db, days=days(30)),
        "dragon_tiger": lambda db: mds.ingest_dragon_tiger(db, trade_date=td()),
        "market_moneyflow": lambda db: mds.ingest_market_moneyflow_daily(db, days=days(10)),
        "block_trades": lambda db: mds.ingest_block_trades(db, trade_date=td()),
        "share_floats": lambda db: mds.ingest_share_floats(db, days=days(7)),
        "repurchases": lambda db: mds.ingest_repurchases(db, days=days(7)),
        "announcements": lambda db: anns.ingest_announcements(db, days=days(3)),
        "price_limits": lambda db: mds.ingest_stock_price_limits(
            db, trade_date=td(), window_days=int(p.get("window_days", 20))
        ),
        "sentiment_daily": lambda db: lus.persist_snapshot(db, None),
        "concept_members": cs.ingest_concept_members,
    }
    # Backfill manages its own per-stock short DB sessions (zero idle-in-transaction connection)
    if job == "company_dossier_backfill":
        from app.services.company_dossier_ingest import backfill_company_dossiers

        raw_batch = p.get("batch_size") or p.get("limit")
        batch_size = int(str(raw_batch)) if raw_batch not in (None, "") else 40
        bf_result = await backfill_company_dossiers(
            async_session_factory,
            batch_size=batch_size,
            only_unsynced=bool(p.get("only_unsynced", True)),
            ttl_days=int(p.get("ttl_days", 7) or 7),
            concurrency=int(p.get("concurrency", 3) or 3),
            delay_sec=float(p.get("delay_sec", 0.05) or 0.05),
            chain_next=bool(p.get("chain_next", True)),
        )
        return {"status": "completed", "type": job, **bf_result}

    shortfall: tuple[str, list[str]] | None = None
    async with async_session_factory() as db:
        if job in simple:
            result: dict[str, Any] = await simple[job](db)
        elif job in ("board_snapshot_eod", "board_snapshot_rewrite"):
            fn = (
                mds.ingest_sector_moneyflow_eod_full
                if job == "board_snapshot_eod"
                else mds.ingest_sector_moneyflow_if_missing
            )
            result = await fn(db)
            shortfall = (job, mds.eod_alert_reasons(result))
        elif job == "limit_up_stock_facts":
            if (day := td()) is None:
                if (md := await mday.resolve_latest_complete_day(db)) is None:
                    return {"status": "failed", "error": "no quotes; cannot resolve trade date"}
                day = md.day
            result = await lus.persist_and_enrich_stock_facts(db, day)
            if reason := result.get("enrich_reason"):
                await jas.record_job_failure(
                    "limit_up_stock_facts", f"EOD enrichment {reason} (trade_date={day})"
                )
        elif job == "market_metrics":
            from app.services import derived_metrics_service as dms

            win = int(p.get("window") or dms.CONVERGE_WINDOW_TRADING_DAYS)
            conv = await dms.converge(
                target=_opt_target(p.get("target")),
                legs=_opt_legs(p.get("legs")),
                window=win,
                alert_job_id="market_metrics_refresh",
            )
            result = {"converge": conv}
        elif job == "company_dossier_incremental":
            from app.services.company_dossier_ingest import ingest_company_dossier_incremental

            result = await ingest_company_dossier_incremental(db, days=days(14))
        elif job == "reconcile":
            from app.core.redis import CacheClient, get_redis_pool
            from app.services import reconciliation_service

            try:
                cache: CacheClient | None = CacheClient(await get_redis_pool())
            except Exception:
                cache = None
            result = await reconciliation_service.reconcile_market_data(db, cache=cache)
        else:
            return {"status": "failed", "error": f"unknown market_data type: {job}"}
        await db.commit()
    if shortfall and shortfall[1]:
        await jas.record_job_failure(shortfall[0], "; ".join(shortfall[1]))
    return {"status": "completed", "type": job, **result}


class MarketDataWorker(BaseWorker):
    queue_key = "market_data.fetch"

    async def process(self, task_id: uuid.UUID, payload: dict[str, Any]) -> dict[str, Any]:
        job = str(payload.get("type") or "")
        if job not in _KNOWN_TYPES:
            return {"status": "failed", "error": f"unknown market_data type: {job}"}
        return await _run(job, {**payload, **(payload.get("params") or {})})
