"""全市场财务报表分批补齐（共用 FinancialIngestService.ingest_stock_financials）。"""

from __future__ import annotations

import logging

from sqlalchemy import select

from app.models.financial import FinancialReportVersion
from app.models.stock import Stock
from app.services.financial_ingest import FinancialIngestService
from app.services.universe_ingest import AnyDict, Sess

logger = logging.getLogger(__name__)
DEFAULT_BATCH_SIZE = 200


async def list_stocks_missing_financials(db: Sess, *, limit: int) -> list[Stock]:
    done = set((await db.execute(select(FinancialReportVersion.stock_id).distinct())).scalars())
    stocks = (await db.execute(select(Stock).order_by(Stock.id))).scalars().all()
    return [s for s in stocks if s.id not in done][:limit]


async def backfill_financial_batch(db: Sess, *, batch_size: int = DEFAULT_BATCH_SIZE) -> AnyDict:
    if not (pending := await list_stocks_missing_financials(db, limit=batch_size)):
        return {"processed": 0, "failed": 0, "message": "no stocks missing financials"}
    svc, failed = FinancialIngestService(), []
    for s in pending:
        try:
            await svc.ingest_stock_financials(db, exchange=s.exchange, symbol=s.symbol)
            await db.commit()
        except Exception as exc:  # noqa: BLE001
            logger.exception(f"financial backfill failed for {s.exchange}/{s.symbol}: {exc}")
            failed.append(f"{s.exchange}/{s.symbol}")
            await db.rollback()
    logger.info(f"financial backfill batch: processed={len(pending)} failed={len(failed)}")
    if failed:
        logger.warning(f"failed stocks: {', '.join(failed)}")
    return {"processed": len(pending), "failed": len(failed), "failed_symbols": failed}
