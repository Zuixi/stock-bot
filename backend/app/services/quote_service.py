"""K 线与最新行情查询、前复权计算及复权因子回补服务。"""

from __future__ import annotations

import logging
import math
from datetime import date, datetime

from app.core import database as db_mod
from app.core import redis as redis_mod
from app.core.providers import tushare_client as tc
from app.core.redis import CacheClient
from app.repositories import quote_repo, stock_repo
from app.schemas import quote as qs
from app.services.universe_ingest import EXCHANGE_TO_TS_SUFFIX, AnyDict, OptDate, Sess, cached_model

logger = logging.getLogger(__name__)
ADJ_FACTOR_BACKFILL_CD_KEY = "quote:adj-factor:backfill-cd:{exchange}:{symbol}"
ADJ_FACTOR_BACKFILL_CD_TTL, ADJ_FACTOR_REPAIR_MAX_STOCKS = 300, 100


def kline_cache_key(
    exchange: str, symbol: str, start_date: OptDate, end_date: OptDate, adjust: str = "raw"
) -> str:
    s = start_date.isoformat() if start_date else "all"
    e = end_date.isoformat() if end_date else "all"
    return f"quote:kline:{exchange}:{symbol}:{s}:{e}:{adjust}"


def map_adj_factor_rows(rows: list[AnyDict]) -> list[tuple[date, float]]:
    out: list[tuple[date, float]] = []
    for row in rows:
        td, fac = str(row.get("trade_date", "")).strip(), row.get("adj_factor")
        if len(td) == 8 and fac is not None:
            try:
                d, fv = datetime.strptime(td, "%Y%m%d").date(), float(fac)
                if math.isfinite(fv):
                    out.append((d, fv))
            except (ValueError, TypeError):
                pass
    return out


def apply_qfq(rows: list[qs.DailyQuoteOut]) -> list[qs.DailyQuoteOut] | None:
    if not rows:
        return None
    ordered = sorted(rows, key=lambda r: r.trade_date)
    if any(r.adj_factor is None for r in ordered):
        return None
    base = ordered[-1].adj_factor
    assert base is not None
    out: list[qs.DailyQuoteOut] = []
    for r in ordered:
        assert r.adj_factor is not None
        k = r.adj_factor / base
        upd = {
            f: (round(v * k, 2) if (v := getattr(r, f)) is not None else None)
            for f in ("open", "high", "low")
        }
        out.append(r.model_copy(update={**upd, "close": round(r.close * k, 2)}))
    return out


async def get_kline(
    db: Sess,
    cache: CacheClient,
    exchange: str,
    symbol: str,
    start_date: OptDate = None,
    end_date: OptDate = None,
    adjust: str = "raw",
) -> qs.KlineResponse | None:
    if (stock := await stock_repo.get_stock_by_symbol(db, exchange, symbol)) is None:
        return None
    key = kline_cache_key(exchange, symbol, start_date, end_date, adjust)
    if cached := await cache.get(key):
        return qs.KlineResponse(**cached)
    quotes = await quote_repo.get_kline(db, stock.id, start_date, end_date)
    data = [qs.DailyQuoteOut.model_validate(q) for q in quotes]
    complete = bool(data) and all(q.adj_factor is not None for q in quotes)
    if adjust == "qfq" and complete:
        data = apply_qfq(data) or data
    hdr = {"symbol": symbol, "name": stock.name, "exchange": exchange}
    resp = qs.KlineResponse(**hdr, data=data, adjust=adjust, adjust_available=complete)
    if not (adjust == "qfq" and not complete):
        await cache.set(key, resp.model_dump(mode="json"), ttl=600)
    return resp


async def get_latest_quote(
    db: Sess, cache: CacheClient, exchange: str, symbol: str
) -> qs.LatestQuoteOut | None:
    if (stock := await stock_repo.get_stock_by_symbol(db, exchange, symbol)) is None:
        return None

    async def _load() -> qs.LatestQuoteOut | None:
        if (q := await quote_repo.get_latest_quote(db, stock.id)) is None:
            return None
        amt = float(q.amount) if q.amount else None
        return qs.LatestQuoteOut(
            symbol=symbol,
            name=stock.name,
            exchange=exchange,
            trade_date=q.trade_date,
            close=float(q.close),
            volume=q.volume,
            amount=amt,
        )

    return await cached_model(
        cache, f"quote:latest:{exchange}:{symbol}", 600, qs.LatestQuoteOut, _load
    )


async def backfill_adj_factor(exchange: str, symbol: str) -> AnyDict:
    cd_key = ADJ_FACTOR_BACKFILL_CD_KEY.format(exchange=exchange, symbol=symbol)
    try:
        async with db_mod.async_session_factory() as db:
            if (stock := await stock_repo.get_stock_by_symbol(db, exchange, symbol)) is None:
                return {"symbol": symbol, "status": "skipped", "reason": "stock not found"}
            if await quote_repo.latest_adj_factor_present(db, stock.id):
                return {"symbol": symbol, "status": "skipped", "reason": "already backfilled"}
            tc_code = f"{symbol}.{EXCHANGE_TO_TS_SUFFIX[exchange]}"
            df = await tc.get_tushare_client().fetch_adj_factor(ts_code=tc_code)
            factors = map_adj_factor_rows(df.to_dict("records"))
            updated = await quote_repo.update_adj_factors(db, stock.id, factors) if factors else 0
            await db.commit()
        cache = CacheClient(await redis_mod.get_redis_pool())
        await cache.delete_pattern(f"quote:kline:{exchange}:{symbol}:*")
        await cache.set(cd_key, 1, ttl=ADJ_FACTOR_BACKFILL_CD_TTL)
        logger.info(f"[adj_factor backfill] {exchange}.{symbol} updated={updated}")
        return {"symbol": symbol, "status": "ok", "updated": updated}
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"[adj_factor backfill] {exchange}.{symbol} failed: {exc}")
        try:
            cache = CacheClient(await redis_mod.get_redis_pool())
            await cache.set(cd_key, 1, ttl=ADJ_FACTOR_BACKFILL_CD_TTL)
        except Exception:  # noqa: BLE001,S110
            pass
        return {"symbol": symbol, "status": "error", "reason": str(exc)}


async def backfill_missing_adj_factors(
    db: Sess, *, start: date, end: date, max_stocks: int = ADJ_FACTOR_REPAIR_MAX_STOCKS
) -> dict[str, int]:
    stats = dict.fromkeys(("stocks", "rows", "failed", "unfilled", "remaining"), 0)
    if not (pairs := await quote_repo.list_missing_adj_factor_pairs(db, start, end)):
        return stats
    cands = sorted({sid for sid, _ in pairs})
    selected = cands[:max_stocks] if max_stocks > 0 else cands
    stats["remaining"] = len(cands) - len(selected)
    gaps: dict[int, list[date]] = {}
    for sid, td in await quote_repo.list_missing_adj_factor_dates_for_stocks(db, selected):
        gaps.setdefault(sid, []).append(td)
    client = tc.get_tushare_client()
    for sid in selected:
        if not (mdays := gaps.get(sid)):
            continue
        mset = set(mdays)
        try:
            stock = await stock_repo.get_stock_by_id(db, sid)
            sfx = EXCHANGE_TO_TS_SUFFIX.get(stock.exchange) if stock is not None else None
            if stock is None or sfx is None:
                stats["failed"] += 1
                continue
            s, e = f"{mdays[0]:%Y%m%d}", f"{mdays[-1]:%Y%m%d}"
            df = await client.fetch_adj_factor(
                ts_code=f"{stock.symbol}.{sfx}", start_date=s, end_date=e
            )
            factors = [(d, f) for d, f in map_adj_factor_rows(df.to_dict("records")) if d in mset]
            if factors:
                stats["rows"] += await quote_repo.update_adj_factors(db, sid, factors)
                await db.commit()
                try:
                    cache = CacheClient(await redis_mod.get_redis_pool())
                    await cache.delete_pattern(f"quote:kline:{stock.exchange}:{stock.symbol}:*")
                except Exception:  # noqa: BLE001
                    logger.warning(
                        f"[adj_factor repair] cache inv failed {stock.symbol}", exc_info=True
                    )
            if len(factors) < len(mdays):
                stats["unfilled"] += 1
                logger.warning(
                    f"[adj_factor] {stock.symbol}.{sfx} unfilled {len(factors)}/{len(mdays)}"
                )
            stats["stocks"] += 1
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            stats["failed"] += 1
            logger.warning(f"[adj_factor repair] stock_id={sid} failed: {exc}")
    logger.info(f"[adj_factor repair] {start}..{end} {stats}")
    return stats
