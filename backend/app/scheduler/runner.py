"""Scheduler process entry point — runs APScheduler with collection & reconcile jobs."""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.scheduler import jobs as j

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(name)s  %(message)s")
logger = logging.getLogger(__name__)
INTRADAY_GRACE_SEC, _TZ = 300, "Asia/Shanghai"
_INTRADAY_IDS = frozenset(
    "sse_trade_hours sse_trade_close sse_post_close sector_moneyflow_poll "
    "intraday_sentiment_poll announcements_poll research_reports_daily".split()
)
_CRON_TABLE = """
reconcile_post_chain      reconcile_market_data_job   mon-fri 17 45
reconcile_weekend_catchup reconcile_market_data_job   * 10 0
sse_trade_hours           sse_trade_hours_job         mon-fri 9-14 */10
sse_trade_close           sse_trade_hours_job         mon-fri 15 0
sse_post_close            sse_post_close_job          mon-fri 15 30
daily_quotes_backfill     daily_quotes_backfill_job   mon-fri 16 30
daily_basic_backfill      daily_basic_backfill_job    mon-fri 16 45
industry_metrics_refresh  industry_metrics_refresh_job mon-fri 17 5
securities_refresh        securities_refresh_job      mon-fri 17 10
global_index_daily        global_index_daily_job      * 17 30
sector_moneyflow_poll     sector_moneyflow_job        mon-fri 9-15 */5
board_snapshot_eod        board_snapshot_eod_job      mon-fri 15 5
board_snapshot_rewrite    board_snapshot_rewrite_job  mon-fri 15 35
intraday_sentiment_poll   intraday_sentiment_poll_job mon-fri 9-15 */5
market_moneyflow_daily    market_moneyflow_daily_job  mon-fri 16 20
northbound_daily          northbound_daily_job        mon-fri 16 10
block_trade_daily         block_trade_daily_job       mon-fri 17 0
share_float_daily         share_float_daily_job       mon-fri 17 30
repurchase_daily          repurchase_daily_job        mon-fri 17 40
dragon_tiger_daily        dragon_tiger_daily_job      mon-fri 18 0
concept_members_refresh   concept_members_refresh_job mon-fri 18 20
price_limits_daily        price_limits_daily_job      mon-fri 16 50
sentiment_daily           sentiment_daily_job         mon-fri 17 15
limit_up_stock_facts      limit_up_stock_facts_job    mon-fri 17 20
market_panorama_daily     market_panorama_daily_job   mon-fri 17 25
announcements_poll        announcements_poll_job      * 8-22 */10
research_reports_daily    research_reports_daily_job  * 18 40
financial_backfill        financial_backfill_job      mon-fri 7-8,15-23 0,20,40
sector_moneyflow_capture  sector_moneyflow_capture_job mon-fri 15-16 15,25,45,55
reconcile_weekly_deep     reconcile_weekly_deep_job   sat 4 0
independent_verify        independent_verify_job      sat 4 30
data_retention_weekly     data_retention_job          sat 3 30
partition_maintenance     partition_maintenance_job   d1 3 0
universe_refresh          universe_refresh_job        sat 9 0
"""


def _cron(first: str, hour: str, minute: str) -> CronTrigger:
    kw: dict[str, Any] = {"hour": hour, "minute": minute, "timezone": _TZ}
    if first.startswith("d"):
        kw["day"] = int(first[1:])
    elif first != "*":
        kw["day_of_week"] = first
    return CronTrigger(**kw)


def create_scheduler() -> AsyncIOScheduler:
    defs = {"misfire_grace_time": None, "coalesce": True, "max_instances": 1}
    sched = AsyncIOScheduler(timezone=_TZ, job_defaults=defs)

    def reg(fn: Any, trig: Any, jid: str, name: str | None = None, **kw: Any) -> None:
        sched.add_job(
            fn,
            trig,
            id=jid,
            name=name or jid.replace("_", " ").title(),
            replace_existing=True,
            **kw,
        )

    t0 = DateTrigger(run_date=datetime.now(ZoneInfo(_TZ)) + timedelta(seconds=120))
    reg(j.reconcile_market_data_job, t0, "startup_reconcile")
    for jid, hr, mn in j.RECONCILE_RETRY_TICKS:
        reg(
            j.reconcile_retry_job,
            _cron("mon-fri", str(hr), str(mn)),
            jid,
            f"Reconcile retry {hr:02d}:{mn:02d}",
        )
    for line in _CRON_TABLE.strip().splitlines():
        jid, fn_name, first, ch, cm = line.split()
        extra: dict[str, Any] = (
            {"misfire_grace_time": INTRADAY_GRACE_SEC} if jid in _INTRADAY_IDS else {}
        )
        reg(getattr(j, fn_name), _cron(first, ch, cm), jid, None, **extra)
    reg(j.retry_dispatch_job, IntervalTrigger(seconds=60, timezone=_TZ), "retry_dispatcher")
    return sched


async def main() -> None:
    sched = create_scheduler()
    sched.start()
    logger.info("Scheduler started — %d jobs registered", len(sched.get_jobs()))
    stop, loop = asyncio.Event(), asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass
    try:
        await stop.wait()
    except KeyboardInterrupt:
        pass
    finally:
        from app.services.sse_scraper_service import close_http_client

        await close_http_client()
        sched.shutdown(wait=False)
        logger.info("Scheduler stopped")


if __name__ == "__main__":
    asyncio.run(main())
