"""Worker process entry point: starts all consumer workers concurrently."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.database import async_session_factory
from app.core.redis import CacheClient, get_redis_pool
from app.schemas.task import FetchUniverseRequest
from app.services import industry_metric_service as ims
from app.services import securities_service as ss
from app.services.financial_ingest import FinancialIngestService
from app.services.tushare_ingest import TuShareIngestService
from app.workers.base_worker import BaseWorker, TuShareDateRangeWorker, require_date_range
from app.workers.daily_basic_worker import DailyBasicWorker
from app.workers.market_data_worker import MarketDataWorker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(name)s  %(message)s")
logger = logging.getLogger(__name__)
_EX_ALIAS = {
    "sse": "Shanghai_Stocks",
    "shanghai_stocks": "Shanghai_Stocks",
    "szse": "Shenzen_Stocks",
    "shenzen_stocks": "Shenzen_Stocks",
    "bse": "Beijing_Stocks",
    "beijing_stocks": "Beijing_Stocks",
}


class _FnWorker(BaseWorker):
    def __init__(
        self, qk: str, fn: Callable[[Any, dict[str, Any]], Awaitable[dict[str, Any]]]
    ) -> None:
        self.queue_key, self._fn = qk, fn

    async def process(self, task_id: uuid.UUID, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._commit_run(lambda db: self._fn(db, payload))


class UniverseWorker(BaseWorker):
    queue_key = "universe.fetch"

    async def process(self, task_id: uuid.UUID, payload: dict[str, Any]) -> dict[str, Any]:
        req = FetchUniverseRequest.model_validate(payload)
        try:
            async with async_session_factory() as db:
                cache = CacheClient(await get_redis_pool())
                res = await TuShareIngestService().ingest_stock_universe(
                    db, req.exchange, enrich_company=req.include_details
                )
                await cache.delete_pattern("stock:list:*")
                await cache.delete_pattern("stock:categories:*")
            return res
        except Exception as exc:
            logger.error("TuShare ingest failed: %s", exc, exc_info=True)
            return {
                "inserted": 0,
                "skipped": 0,
                "exchange": req.exchange,
                "source": "tushare",
                "error": str(exc),
            }


class QuotesWorker(TuShareDateRangeWorker):
    queue_key, ingest_method = "quotes.fetch", "ingest_daily_quotes"

    async def process(self, task_id: uuid.UUID, payload: dict[str, Any]) -> dict[str, Any]:
        if not (raw := payload.get("exchange") or ""):
            raise ValueError("'exchange' is required in payload")
        start, end = require_date_range(payload)
        ex = _EX_ALIAS.get(raw.lower().strip(), raw)
        return await self._run_date_range(task_id, start, end, {"exchange": ex})


async def _fin(db: Any, p: dict[str, Any]) -> dict[str, Any]:
    ex, sym = p.get("exchange"), p.get("symbol")
    if not ex or not sym:
        raise ValueError("'exchange' and 'symbol' are required")
    s, e = p.get("start_date") or "", p.get("end_date") or ""
    return await FinancialIngestService().ingest_stock_financials(
        db, exchange=ex, symbol=sym, start_date=s, end_date=e
    )


async def main() -> None:
    ws: list[BaseWorker] = [
        UniverseWorker(),
        QuotesWorker(),
        DailyBasicWorker(),
        _FnWorker("financial.fetch", _fin),
        _FnWorker(
            "industry_metrics.fetch",
            lambda db, p: ims.ingest_industry_metrics(
                db,
                industry_key=p.get("industry_key", "pig"),
                source=p.get("source"),
                months=int(p.get("months", 37)),
                force=True,
            ),
        ),
        _FnWorker(
            "securities.fetch",
            lambda db, p: ss.ingest_industry_securities(
                db, p.get("industry_key", "pig"), backfill_days=int(p.get("backfill_days", 365))
            ),
        ),
        MarketDataWorker(),
    ]
    logger.info("Starting %d worker(s)", len(ws))
    await asyncio.gather(*(w.run() for w in ws))


if __name__ == "__main__":
    asyncio.run(main())
