"""TuShare 股票名录、日线、指数与每日指标采集入库服务。"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.core.providers.tushare_client import EXCHANGE_TO_TUSHARE, TuShareClient, get_tushare_client
from app.models.daily_basic import DailyBasicIndicator
from app.models.index_daily import IndexDaily
from app.models.quote import DailyQuote
from app.models.stock import Stock, StockHistory
from app.repositories import daily_basic_repo, index_repo, quote_repo, stock_repo
from app.services import universe_ingest as ui
from app.services.data_saver import DataSaver
from app.services.ingest_pipeline import record_batch, record_quarantine

logger = logging.getLogger(__name__)
_STATUS_MAP = {"L": "上市", "D": "退市", "P": "暂停上市", "G": "过会未交易"}
_STOCK_DIRECT_FIELDS = set(
    "ts_code symbol name area industry fullname enname cnspell market exchange "
    "curr_type list_status list_date delist_date is_hs act_name act_ent_type".split()
)
_STOCK_COPY = "area industry enname cnspell market curr_type is_hs act_name act_ent_type".split()
_BASIC_COLS = (
    "close turnover_rate turnover_rate_f volume_ratio pe pe_ttm pb ps ps_ttm "
    "dv_ratio dv_ttm total_share float_share free_share total_mv circ_mv".split()
)
_OHLCV = [
    tuple(p.split(":"))
    for p in "open:open high:high low:low pre_close:pre_close volume:vol amount:amount".split()
]
_b = ui._to_builtin
_UpsertFn = Callable[[ui.Sess, list[Any]], Awaitable[int]]
_ohlcv = lambda r: {d: _b(r.get(s)) for d, s in _OHLCV}  # noqa: E731


def _build_row(qmode: bool, sid: int, td: date, r: dict[Any, Any], c: Any = None) -> Any:
    if qmode:
        kw = {"stock_id": sid, "trade_date": td, "close": c, "adj_factor": None}
        return DailyQuote(**kw, source="tushare:daily", pct_chg=_b(r.get("pct_chg")), **_ohlcv(r))
    vals = {f: _b(r.get(f)) for f in _BASIC_COLS}
    return DailyBasicIndicator(stock_id=sid, trade_date=td, source="tushare:daily_basic", **vals)


async def _chunked_upsert(db: ui.Sess, rows: list[Any], fn: _UpsertFn, commit: bool = True) -> int:
    up = 0
    for i in range(0, len(rows), 500):
        up += await fn(db, rows[i : i + 500])
        if commit:
            await db.commit()
    return up


class TuShareIngestService:
    """High-level ingest operations backed by TuShare Pro API."""

    def __init__(
        self, client: TuShareClient | None = None, data_saver: DataSaver | None = None
    ) -> None:
        self.client, self.saver = client or get_tushare_client(), data_saver or DataSaver()

    async def ingest_stock_universe(
        self, db: ui.Sess, exchange: str, *, list_status: str = "L", enrich_company: bool = True
    ) -> ui.AnyDict:
        ts_exch, now = EXCHANGE_TO_TUSHARE.get(exchange, exchange), datetime.now(UTC)
        df = await self.client.fetch_stock_basic(exchange, list_status=list_status)
        if df.empty:
            logger.warning(f"TuShare stock_basic returned empty for exchange={exchange}")
            return {"inserted": 0, "skipped": 0, "exchange": exchange}
        await self.saver.save_dataframe(
            "stock_basic", df, {"exchange": ts_exch, "list_status": list_status}, exchange=ts_exch
        )
        co_map: dict[str, ui.AnyDict] = {}
        if enrich_company:
            try:
                df_co = await self.client.fetch_stock_company(exchange)
                if not df_co.empty:
                    await self.saver.save_dataframe(
                        "stock_company", df_co, {"exchange": ts_exch}, exchange=ts_exch
                    )
                    co_map = {
                        c: r
                        for r in df_co.to_dict("records")
                        if (c := str(r.get("ts_code", "")).strip())
                    }
            except Exception as exc:
                logger.warning(f"stock_company enrichment failed: {exc}")
        inserted = skipped = 0
        for row in df.to_dict("records"):
            tc = str(row.get("ts_code", "")).strip()
            sym, name = tc.split(".")[0], str(row.get("name", "")).strip()
            if not sym or not name:
                skipped += 1
                continue
            sfx = tc.rsplit(".", 1)[-1].upper() if "." in tc else ""
            exch = ui.SUFFIX_TO_EXCHANGE.get(sfx, exchange)
            det: ui.AnyDict = {k: _b(v) for k, v in row.items() if k not in _STOCK_DIRECT_FIELDS}
            det.update(ts_code=tc, source="tushare::stock_basic")
            if co := co_map.get(tc):
                det["company"] = {k: _b(v) for k, v in co.items()}
            rst, cp = (
                _b(row.get("list_status")) or None,
                {k: _b(row.get(k)) or None for k in _STOCK_COPY},
            )
            ld, dd = (
                ui.parse_listing_date(row.get("list_date")),
                ui.parse_listing_date(row.get("delist_date")),
            )
            st_lbl = _STATUS_MAP.get(str(rst or "").strip())
            m1 = {
                "exchange": exch,
                "symbol": sym,
                "name": name,
                "category": exch,
                "csrc_code": None,
            }
            m2 = {
                "full_name": _b(row.get("fullname")) or None,
                "list_status": rst,
                "csrc_desc": cp["industry"],
            }
            m3 = {"list_date": ld, "delist_date": dd, "province": cp["area"], "status": st_lbl}
            common: ui.AnyDict = {**cp, **m1, **m2, **m3, "detail": det or None, "asof": now}
            raw_rec = {k: _b(v) for k, v in row.items()}
            if co:
                raw_rec["__company__"] = det["company"]
            await stock_repo.upsert_stock(db, Stock(**common))
            url = f"tushare::stock_basic?exchange={ts_exch}"
            await stock_repo.insert_stock_history(
                db, StockHistory(**common, source_url=url, raw=raw_rec)
            )
            inserted += 1
            if inserted % 250 == 0:
                await db.commit()
        await db.commit()
        logger.info(f"TuShare universe done: {exchange} inserted={inserted} skipped={skipped}")
        return {"inserted": inserted, "skipped": skipped, "exchange": exchange, "source": "tushare"}

    async def _ingest_daily_market(
        self,
        db: ui.Sess,
        td: str,
        domain: str,
        api: str,
        df: Any,
        upsert_fn: _UpsertFn,
        req_close: bool,
    ) -> ui.AnyDict:
        if df.empty:
            logger.info(f"No {api} data for trade_date={td}")
            return {"saved": 0, "upserted": 0, "trade_date": td}
        raw_path = await self.saver.save_dataframe(
            api, df, {"trade_date": td}, exchange=f"all_{td}"
        )
        sid_map = await self._build_stock_id_map(db)
        if not sid_map:
            logger.error(f"No stocks in DB — 全市场 {len(df)} 行被丢弃 trade_date={td}")
            return {"saved": len(df), "upserted": 0, "trade_date": td}
        pdate, items, unknown, rejected = datetime.strptime(td, "%Y%m%d").date(), [], [], []
        for row in df.to_dict("records"):
            tc = str(row.get("ts_code", "")).strip()
            if (sid := sid_map.get(tc)) is None:
                unknown.append(tc)
                p = {str(k): _b(v) for k, v in row.items()}
                rejected.append({"reason_code": "mapping.unknown_key", "row_key": tc, "payload": p})
            elif req_close:
                if (c := _b(row.get("close"))) is None:
                    p = {str(k): _b(v) for k, v in row.items()}
                    rejected.append(
                        {"reason_code": "value.required_null", "row_key": tc, "payload": p}
                    )
                else:
                    items.append(_build_row(True, sid, pdate, row, c))
            else:
                items.append(_build_row(False, sid, pdate, row))
        up = await _chunked_upsert(db, items, upsert_fn)
        blk = [r for r in rejected if r["reason_code"] != "mapping.unknown_key"]
        has_pct = req_close and "pct_chg" in df.columns and len(df)
        pct_ok = float(df["pct_chg"].notna().mean()) >= 0.99 if has_pct else not req_close
        st = "accepted" if not blk and up / max(len(sid_map), 1) >= 0.9 and pct_ok else "partial"
        bid = None
        try:
            async with db.begin_nested():
                b1: ui.AnyDict = {"domain": domain, "business_date": pdate, "source": "tushare"}
                b2: ui.AnyDict = {
                    "capture_kind": "eod_full",
                    "params": {"trade_date": td},
                    "rows_fetched": len(df),
                }
                b3: ui.AnyDict = {
                    "rows_accepted": up,
                    "rows_quarantined": len(rejected),
                    "status": st,
                }
                bid = await record_batch(db, **b1, **b2, **b3, raw_path=str(raw_path))
                await record_quarantine(
                    db, batch_id=bid, domain=domain, business_date=pdate, rejected=rejected
                )
            await db.commit()
        except Exception:  # noqa: BLE001
            logger.warning(f"{domain} batch ledger write failed", exc_info=True)
        sk = len(rejected)
        logger.info(f"{domain} done: td={td} fetched={len(df)} upserted={up} skipped={sk}")
        if unknown:
            logger.warning(
                f"{domain} ingest 丢弃 {len(unknown)} 行：ts_code 不在 stocks 名录中"
                f"（名录滞后，需刷新 universe）trade_date={td} sample={unknown[:5]}"
            )
        o1: ui.AnyDict = {"saved": len(df), "upserted": up, "skipped": sk, "trade_date": td}
        out: ui.AnyDict = {**o1, "batch_id": bid, "quarantined": sk}
        if req_close:
            out["unknown_ts_codes"] = len(unknown)
        return out

    async def ingest_daily_quotes(self, db: ui.Sess, trade_date: str) -> ui.AnyDict:
        df = await self.client.fetch_daily(trade_date=trade_date)
        return await self._ingest_daily_market(
            db, trade_date, "daily_quotes", "daily", df, quote_repo.upsert_quotes, True
        )

    async def ingest_daily_basic(self, db: ui.Sess, trade_date: str) -> ui.AnyDict:
        df = await self.client.fetch_daily_basic(trade_date=trade_date)
        return await self._ingest_daily_market(
            db,
            trade_date,
            "daily_basic",
            "daily_basic",
            df,
            daily_basic_repo.upsert_daily_basics,
            False,
        )

    async def list_stocks_missing_daily_coverage(
        self, db: ui.Sess, *, years: int = 3, asof_date: ui.OptDate = None, tolerance_days: int = 10
    ) -> list[ui.AnyDict]:
        asof, win = (a := asof_date or date.today()), a - timedelta(days=365 * years)
        if not (stocks := await stock_repo.list_all_stocks(db)):
            return []
        sids = [s.id for s in stocks]
        bmap = await quote_repo.get_trade_date_bounds_for_stocks(
            db, stock_ids=sids, start_date=win, end_date=asof
        )
        missing: list[ui.AnyDict] = []
        for s in stocks:
            exp = max(s.list_date or win, win)
            if exp > asof:
                continue
            b0 = {"stock_id": s.id, "exchange": s.exchange, "symbol": s.symbol}
            base = {**b0, "expected_start": exp, "asof_date": asof}
            if (b := bmap.get(s.id)) is None:
                missing.append({**base, "reason": "no_data"})
            elif (
                (b[0] - exp).days > tolerance_days
                or (asof - b[1]).days > tolerance_days
                or b[2] <= 0
            ):
                gap = {"reason": "gap", "current_min": b[0], "current_max": b[1], "row_count": b[2]}
                missing.append({**base, **gap})
        return missing

    async def _ingest_stock_range(
        self,
        db: ui.Sess,
        fetch_fn: Callable[..., Awaitable[Any]],
        upsert_fn: _UpsertFn,
        qmode: bool,
        *,
        stock_id: int,
        exchange: str,
        symbol: str,
        start_date: date,
        end_date: date,
        save_raw: bool = False,
    ) -> ui.AnyDict:
        sfx = ui.EXCHANGE_TO_TS_SUFFIX.get(exchange, "")
        tc = f"{symbol}.{sfx}" if sfx else symbol
        empty: ui.AnyDict = {"stock_id": stock_id, "symbol": symbol, "upserted": 0}
        if qmode:
            empty["saved"] = 0
        if not tc.endswith((".SH", ".SZ", ".BJ")):
            return empty
        s_s, e_s = f"{start_date:%Y%m%d}", f"{end_date:%Y%m%d}"
        df = await fetch_fn(ts_code=tc, start_date=s_s, end_date=e_s)
        if df.empty:
            return empty
        if save_raw:
            p = {"ts_code": tc, "start_date": s_s, "end_date": e_s}
            await self.saver.save_dataframe("daily", df, p, exchange=tc.replace(".", "_"))
        items, sk = [], 0
        for r in df.to_dict("records"):
            td = str(r.get("trade_date", "")).strip()
            c = _b(r.get("close")) if qmode else None
            if len(td) != 8 or (qmode and c is None):
                sk += 1
                continue
            items.append(_build_row(qmode, stock_id, datetime.strptime(td, "%Y%m%d").date(), r, c))
        up = await _chunked_upsert(db, items, upsert_fn, False)
        o1: ui.AnyDict = {"stock_id": stock_id, "symbol": symbol, "ts_code": tc}
        out: ui.AnyDict = {**o1, "saved": len(df), "upserted": up}
        if qmode:
            out["skipped"] = sk
        return out

    async def ingest_daily_quotes_for_stock(self, db: ui.Sess, **kw: Any) -> ui.AnyDict:
        return await self._ingest_stock_range(
            db, self.client.fetch_daily, quote_repo.upsert_quotes, True, **kw
        )

    async def ingest_daily_basic_for_stock(self, db: ui.Sess, **kw: Any) -> ui.AnyDict:
        return await self._ingest_stock_range(
            db, self.client.fetch_daily_basic, daily_basic_repo.upsert_daily_basics, False, **kw
        )

    async def ingest_index_daily(
        self, db: ui.Sess, ts_code: str, start_date: str = "", end_date: str = ""
    ) -> ui.AnyDict:
        df = await self.client.fetch_index_daily(
            ts_code=ts_code, start_date=start_date, end_date=end_date
        )
        if df.empty:
            logger.info(f"No index_daily data for ts_code={ts_code}")
            return {"ts_code": ts_code, "upserted": 0}
        p = {"ts_code": ts_code, "start_date": start_date, "end_date": end_date}
        await self.saver.save_dataframe("index_daily", df, p, exchange=ts_code.replace(".", "_"))
        rows = []
        for r in df.to_dict("records"):
            td = str(r.get("trade_date", "")).strip()
            if (c := _b(r.get("close"))) is not None and len(td) == 8:
                dt = datetime.strptime(td, "%Y%m%d").date()
                rows.append(IndexDaily(ts_code=ts_code, trade_date=dt, close=c, **_ohlcv(r)))
        up = await _chunked_upsert(db, rows, index_repo.upsert_index_dailies)
        logger.info(f"Index daily done: {ts_code} fetched={len(df)} upserted={up}")
        return {"ts_code": ts_code, "fetched": len(df), "upserted": up}

    async def _build_stock_id_map(self, db: ui.Sess) -> dict[str, int]:
        return await stock_repo.build_ts_code_to_stock_id(db)
