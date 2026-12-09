"""Quantitative market-news boards: Dragon Tiger & Block Trades with watchlist/news cross-links."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.content import ContentEntity, ContentItem
from app.models.market_data import BlockTrade, DragonTigerEntry
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.schemas.content import (
    NewsBlockTradeBoardOut,
    NewsBlockTradeDealOut,
    NewsBlockTradeRowOut,
    NewsBlockTradeSummaryOut,
    NewsDragonTigerBoardOut,
    NewsDragonTigerRowOut,
    NewsDragonTigerSummaryOut,
)
from app.services.content_service import load_user_watchlist_symbols

DT, BT, DQ, CE, CI = DragonTigerEntry, BlockTrade, DailyQuote, ContentEntity, ContentItem
_SH = ZoneInfo("Asia/Shanghai")


async def _recent_dates(db: AsyncSession, model: type[Any], limit: int = 20) -> list[date]:
    q = (
        select(model.trade_date)
        .group_by(model.trade_date)
        .order_by(model.trade_date.desc())
        .limit(limit)
    )
    return [d for d in (await db.execute(q)).scalars().all() if d is not None]


async def _related_content_counts(
    db: AsyncSession, symbols: set[str], target_date: date
) -> dict[str, int]:
    if not symbols:
        return {}
    start_dt = datetime(
        target_date.year, target_date.month, target_date.day, tzinfo=_SH
    ) - timedelta(days=3)
    end_dt = datetime(target_date.year, target_date.month, target_date.day, tzinfo=_SH) + timedelta(
        days=2
    )
    q = (
        select(CE.entity_id, func.count(func.distinct(CI.id)))
        .join(CI, CI.id == CE.content_id)
        .where(
            CE.entity_type == "stock",
            CE.entity_id.in_(list(symbols)),
            CI.published_at >= start_dt,
            CI.published_at < end_dt,
        )
        .group_by(CE.entity_id)
    )
    return {str(sym): int(cnt) for sym, cnt in (await db.execute(q)).all()}


async def _stock_meta_and_close(
    db: AsyncSession, symbols: set[str], target_date: date
) -> tuple[dict[str, tuple[str | None, str | None]], dict[str, tuple[float | None, float | None]]]:
    if not symbols:
        return {}, {}
    srows = (
        await db.execute(
            select(Stock.id, Stock.symbol, Stock.name, Stock.industry)
            .where(Stock.symbol.in_(list(symbols)))
            .order_by(Stock.symbol, Stock.id)
        )
    ).all()
    meta: dict[str, tuple[str | None, str | None]] = {}
    id_to_sym: dict[int, str] = {}
    for sid, sym, name, ind in srows:
        if sym in meta:
            continue
        meta[sym] = (name, ind)
        id_to_sym[int(sid)] = sym
    closes: dict[str, tuple[float | None, float | None]] = {}
    if id_to_sym:
        qq = (
            select(DQ.stock_id, DQ.close, DQ.pct_chg)
            .where(
                DQ.stock_id.in_(list(id_to_sym.keys())),
                DQ.trade_date >= target_date - timedelta(days=7),
                DQ.trade_date <= target_date,
            )
            .distinct(DQ.stock_id)
            .order_by(DQ.stock_id, DQ.trade_date.desc())
        )
        for sid, close, pct in (await db.execute(qq)).all():
            closes[id_to_sym[int(sid)]] = (
                None if close is None else float(close),
                None if pct is None else float(pct),
            )
    return meta, closes


async def get_news_dragon_tiger_board(
    db: AsyncSession,
    uid: UUID,
    *,
    trade_date: date | None = None,
    watchlist_only: bool = False,
    q_text: str | None = None,
    direction: Literal["all", "net_buy", "net_sell"] = "all",
    limit: int = 100,
) -> NewsDragonTigerBoardOut:
    avail = await _recent_dates(db, DT, limit=25)
    if not avail:
        return NewsDragonTigerBoardOut()
    target = trade_date or avail[0]
    watchlist = await load_user_watchlist_symbols(db, uid)

    q = select(DT).where(DT.trade_date == target)
    if watchlist_only:
        if not watchlist:
            return NewsDragonTigerBoardOut(
                trade_date=target.isoformat(),
                available_dates=[d.isoformat() for d in avail],
            )
        q = q.where(func.split_part(DT.ts_code, ".", 1).in_(list(watchlist)))
    if direction == "net_buy":
        q = q.where(DT.net_amount > 0)
    elif direction == "net_sell":
        q = q.where(DT.net_amount < 0)
    if q_text and q_text.strip():
        pat = f"%{q_text.strip()}%"
        q = q.where(or_(DT.ts_code.ilike(pat), DT.name.ilike(pat), DT.reason.ilike(pat)))

    rows = list(
        (await db.execute(q.order_by(desc(DT.net_amount).nullslast()).limit(limit))).scalars().all()
    )
    syms = {r.ts_code.split(".")[0] for r in rows}
    meta, _ = await _stock_meta_and_close(db, syms, target)
    rel_counts = await _related_content_counts(db, syms, target)

    items: list[NewsDragonTigerRowOut] = []
    uniq_syms: set[str] = set()
    net_buy_cnt = 0
    total_net = 0.0
    watch_hits = 0

    for r in rows:
        sym = r.ts_code.split(".")[0]
        uniq_syms.add(sym)
        in_w = sym in watchlist
        if in_w:
            watch_hits += 1
        if r.net_amount is not None:
            total_net += float(r.net_amount)
            if r.net_amount > 0:
                net_buy_cnt += 1
        sname, ind = meta.get(sym, (r.name, None))
        items.append(
            NewsDragonTigerRowOut(
                ts_code=r.ts_code,
                symbol=sym,
                name=r.name or sname,
                industry=ind,
                trade_date=r.trade_date.isoformat(),
                close=r.close,
                pct_change=r.pct_change,
                turnover_rate=r.turnover_rate,
                amount=r.amount,
                l_buy=r.l_buy,
                l_sell=r.l_sell,
                l_amount=r.l_amount,
                net_amount=r.net_amount,
                net_rate=r.net_rate,
                amount_rate=r.amount_rate,
                reason=r.reason,
                in_watchlist=in_w,
                related_content_count=rel_counts.get(sym, 0),
            )
        )

    return NewsDragonTigerBoardOut(
        trade_date=target.isoformat(),
        available_dates=[d.isoformat() for d in avail],
        summary=NewsDragonTigerSummaryOut(
            total_count=len(items),
            stock_count=len(uniq_syms),
            net_buy_count=net_buy_cnt,
            total_net_amount=round(total_net, 2),
            watchlist_hits=watch_hits,
        ),
        items=items,
    )


async def get_news_block_trades_board(
    db: AsyncSession,
    uid: UUID,
    *,
    trade_date: date | None = None,
    watchlist_only: bool = False,
    q_text: str | None = None,
    signal_filter: Literal["all", "high_discount", "premium", "inst_buyer"] = "all",
    limit: int = 120,
) -> NewsBlockTradeBoardOut:
    avail = await _recent_dates(db, BT, limit=25)
    if not avail:
        return NewsBlockTradeBoardOut()
    target = trade_date or avail[0]
    watchlist = await load_user_watchlist_symbols(db, uid)

    q = select(BT).where(BT.trade_date == target)
    if watchlist_only:
        if not watchlist:
            return NewsBlockTradeBoardOut(
                trade_date=target.isoformat(),
                available_dates=[d.isoformat() for d in avail],
            )
        q = q.where(func.split_part(BT.ts_code, ".", 1).in_(list(watchlist)))
    raw_deals = list((await db.execute(q.order_by(desc(BT.amount).nullslast()))).scalars().all())

    by_code: dict[str, list[BlockTrade]] = defaultdict(list)
    for d in raw_deals:
        by_code[d.ts_code].append(d)

    syms = {code.split(".")[0] for code in by_code}
    meta, closes = await _stock_meta_and_close(db, syms, target)
    rel_counts = await _related_content_counts(db, syms, target)

    rows: list[NewsBlockTradeRowOut] = []
    q_norm = q_text.strip().lower() if q_text and q_text.strip() else None

    for ts_code, deals in by_code.items():
        sym = ts_code.split(".")[0]
        name, ind = meta.get(sym, (None, None))
        if q_norm and not (
            q_norm in sym.lower()
            or (name and q_norm in name.lower())
            or (ind and q_norm in ind.lower())
            or any(
                (d.buyer and q_norm in d.buyer.lower()) or (d.seller and q_norm in d.seller.lower())
                for d in deals
            )
        ):
            continue
        close, pct_chg = closes.get(sym, (None, None))
        tot_amt = sum(float(d.amount) for d in deals if d.amount is not None)
        tot_vol = sum(float(d.volume) for d in deals if d.volume is not None)
        w_price_num = sum(
            float(d.price) * float(d.volume)
            for d in deals
            if d.price is not None and d.volume is not None and d.volume > 0
        )
        avg_price = (
            round(w_price_num / tot_vol, 2)
            if tot_vol > 0 and w_price_num > 0
            else (
                round(sum(float(d.price) for d in deals if d.price is not None) / len(deals), 2)
                if deals and any(d.price is not None for d in deals)
                else None
            )
        )
        disc_pct = (
            round((avg_price - close) / close * 100.0, 2)
            if avg_price is not None and close is not None and close > 0
            else None
        )
        inst_buyer = any(bool(d.buyer and "机构专用" in d.buyer) for d in deals)
        if disc_pct is not None and disc_pct >= 0:
            sig = "溢价成交"
        elif disc_pct is not None and disc_pct <= -8.0:
            sig = "高折价预警"
        elif inst_buyer:
            sig = "机构接盘"
        else:
            sig = "折价成交"

        if signal_filter == "high_discount" and not (disc_pct is not None and disc_pct <= -8.0):
            continue
        if signal_filter == "premium" and not (disc_pct is not None and disc_pct >= 0):
            continue
        if signal_filter == "inst_buyer" and not inst_buyer:
            continue

        deal_outs = [
            NewsBlockTradeDealOut(
                price=d.price,
                volume=d.volume,
                amount=d.amount,
                discount_pct=(
                    round((float(d.price) - close) / close * 100.0, 2)
                    if d.price is not None and close is not None and close > 0
                    else None
                ),
                buyer=d.buyer,
                seller=d.seller,
                inst_buyer=bool(d.buyer and "机构专用" in d.buyer),
            )
            for d in deals
        ]
        rows.append(
            NewsBlockTradeRowOut(
                ts_code=ts_code,
                symbol=sym,
                name=name,
                industry=ind,
                trade_date=target.isoformat(),
                close=close,
                pct_chg=pct_chg,
                deal_count=len(deals),
                avg_price=avg_price,
                total_volume=round(tot_vol, 2) if tot_vol > 0 else None,
                total_amount=round(tot_amt, 2),
                discount_pct=disc_pct,
                inst_buyer=inst_buyer,
                signal_tag=sig,
                in_watchlist=sym in watchlist,
                related_content_count=rel_counts.get(sym, 0),
                deals=deal_outs,
            )
        )

    rows.sort(key=lambda r: r.total_amount or 0.0, reverse=True)
    rows = rows[:limit]

    tot_deals = sum(r.deal_count for r in rows)
    tot_amt_all = round(sum(r.total_amount or 0.0 for r in rows), 2)
    discs = [r.discount_pct for r in rows if r.discount_pct is not None]
    inst_amt = round(
        sum(
            float(d.amount) for r in rows for d in r.deals if d.inst_buyer and d.amount is not None
        ),
        2,
    )
    high_disc = sum(1 for r in rows if r.discount_pct is not None and r.discount_pct <= -8.0)
    watch_hits = sum(1 for r in rows if r.in_watchlist)

    return NewsBlockTradeBoardOut(
        trade_date=target.isoformat(),
        available_dates=[d.isoformat() for d in avail],
        summary=NewsBlockTradeSummaryOut(
            deal_count=tot_deals,
            stock_count=len(rows),
            total_amount=tot_amt_all,
            avg_discount_pct=round(sum(discs) / len(discs), 2) if discs else None,
            inst_buy_amount=inst_amt,
            high_discount_count=high_disc,
            watchlist_hits=watch_hits,
        ),
        items=rows,
    )
