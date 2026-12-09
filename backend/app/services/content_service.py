"""Content feed, briefing, nav summary, and context service."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import case, desc, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.content import ContentEntity, ContentItem, ContentMetric, UserContentState
from app.models.market_data import BlockTrade, DragonTigerEntry
from app.models.quote import DailyQuote
from app.models.stock import Stock
from app.models.watchlist import UserWatchlist, UserWatchlistItem
from app.repositories import content_repo
from app.schemas.content import (
    BriefBlockTradeTopOut,
    BriefDragonTigerTopOut,
    BriefKpisOut,
    ContentBriefOut,
    ContentContextOut,
    ContentEntityOut,
    ContentFeedOut,
    ContentItemOut,
    ContentMetricOut,
    ContentNavSummaryOut,
    ContentStateStatus,
    ContentStatusFilter,
    ContentStockQuoteOut,
    ImpactLevel,
    MarketBoardBadgeOut,
    NavChannelCountOut,
    PeerReportSummaryOut,
    SourceFreshnessOut,
    TimelineEventOut,
)
from app.services.extraction.base import (
    build_extraction_meta,
    classify_fine_subtype,
    classify_impact,
    extract_rule_tags,
)
from app.services.research_report_service import evaluate_report

CE, CI, CM, UCS = ContentEntity, ContentItem, ContentMetric, UserContentState
DT, BT, DQ = DragonTigerEntry, BlockTrade, DailyQuote
_SH = ZoneInfo("Asia/Shanghai")
_ITEM_ATTRS = (
    "content_type source_name publisher_tier publisher title "
    "published_at ingested_at url review_status"
).split()

_WINDOW_DAYS: dict[str, int] = {"1d": 1, "3d": 3, "7d": 7, "30d": 30}
_INQUIRY_SQL_RE = "(问询函|关注函|监管工作函|监管函|纪律处分|行政监管)"
_FORECAST_SQL_RE = "(业绩预告|业绩快报|业绩修正)"
_PERIODIC_SQL_RE = (
    "(年度报告|半年度报告|第一季度报告|第三季度报告|一季度报告|三季度报告|年报|半年报|季报)"
)


async def load_user_watchlist_symbols(db: AsyncSession, uid: UUID) -> set[str]:
    q = (
        select(UserWatchlistItem.symbol)
        .join(UserWatchlist, UserWatchlistItem.watchlist_id == UserWatchlist.id)
        .where(UserWatchlist.user_id == uid)
    )
    return {str(s).strip() for s in (await db.execute(q)).scalars().all() if s}


async def load_latest_stock_quotes(
    db: AsyncSession, symbols: set[str]
) -> dict[str, ContentStockQuoteOut]:
    if not symbols:
        return {}
    stock_rows = (
        await db.execute(
            select(Stock.id, Stock.symbol, Stock.name, Stock.exchange, Stock.industry)
            .where(Stock.symbol.in_(list(symbols)))
            .order_by(Stock.symbol, Stock.id)
        )
    ).all()
    if not stock_rows:
        return {}
    by_id: dict[int, tuple[str, str | None, str | None, str | None]] = {}
    out: dict[str, ContentStockQuoteOut] = {}
    for sid, sym, name, exch, ind in stock_rows:
        if sym in out:
            continue
        by_id[int(sid)] = (sym, name, exch, ind)
        out[sym] = ContentStockQuoteOut(symbol=sym, name=name, exchange=exch, industry=ind)
    max_d = (await db.execute(select(func.max(DQ.trade_date)))).scalar_one_or_none()
    if max_d is None:
        return out
    cutoff = max_d - timedelta(days=10)
    qq = (
        select(DQ.stock_id, DQ.close, DQ.pct_chg, DQ.trade_date)
        .where(DQ.stock_id.in_(list(by_id.keys())), DQ.trade_date >= cutoff)
        .distinct(DQ.stock_id)
        .order_by(DQ.stock_id, DQ.trade_date.desc())
    )
    for sid, close, pct, td in (await db.execute(qq)).all():
        sym = by_id[int(sid)][0]
        cur = out[sym]
        out[sym] = cur.model_copy(
            update={
                "close": None if close is None else float(close),
                "pct_chg": None if pct is None else float(pct),
                "trade_date": td.isoformat() if td is not None else None,
            }
        )
    return out


async def _load_maps(
    db: AsyncSession, ids: list[int]
) -> tuple[dict[int, list[ContentEntityOut]], dict[int, list[ContentMetricOut]]]:
    emap: dict[int, list[ContentEntityOut]] = defaultdict(list)
    mmap: dict[int, list[ContentMetricOut]] = defaultdict(list)
    if not ids:
        return emap, mmap
    eq = select(CE).where(CE.content_id.in_(ids)).order_by(CE.entity_type, CE.entity_id)
    for r in (await db.execute(eq)).scalars().all():
        emap[int(r.content_id)].append(
            ContentEntityOut(entity_type=r.entity_type, entity_id=r.entity_id)
        )
    mq = (
        select(CM)
        .where(CM.content_id.in_(ids))
        .order_by(CM.content_id, CM.metric_key, CM.period, CM.id)
    )
    for m in (await db.execute(mq)).scalars().all():
        mmap[int(m.content_id)].append(
            ContentMetricOut(
                metric_key=m.metric_key,
                period=m.period,
                value=None if m.value is None else float(m.value),
                value_text=m.value_text,
                unit=m.unit,
                source_span=m.source_span or {},
            )
        )
    return emap, mmap


def _primary_symbol(es: list[ContentEntityOut], ex: dict[str, Any]) -> str | None:
    for e in es:
        if e.entity_type == "stock" and e.entity_id:
            return e.entity_id
    for k in ("stock_code", "sec_code"):
        v = ex.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _build_item(
    item: ContentItem,
    user_state: str | None,
    user_note: str | None,
    es: list[ContentEntityOut],
    ms: list[ContentMetricOut],
    watchlist: set[str],
    quotes: dict[str, ContentStockQuoteOut],
    *,
    include_ineffective: bool = True,
) -> ContentItemOut | None:
    ex = item.extracted or {}
    ev = (
        evaluate_report(
            review_status=item.review_status,
            extracted=ex,
            title=item.title,
            metrics=ms,
            entities=es,
        )
        if item.content_type == "report"
        else None
    )
    if ev is not None and not ev.effective and not include_ineffective:
        return None
    fine_sub = classify_fine_subtype(item.content_type, item.title, ex)
    tags = extract_rule_tags(item.content_type, fine_sub, item.title, ex, ms)
    impact = classify_impact(item.content_type, fine_sub, item.title, ex, ms)
    sym = _primary_symbol(es, ex)
    stock_syms = {e.entity_id for e in es if e.entity_type == "stock"}
    if sym:
        stock_syms.add(sym)
    in_watch = bool(watchlist and (stock_syms & watchlist))
    quote = quotes.get(sym) if sym else None
    upside: float | None = None
    if quote and quote.close and quote.close > 0:
        tp = next((m.value for m in ms if m.metric_key == "target_price" and m.value), None)
        if tp is not None:
            upside = round((tp - quote.close) / quote.close * 100.0, 2)
    return ContentItemOut(
        id=int(item.id),
        **{k: getattr(item, k) for k in _ITEM_ATTRS},
        extracted=ex,
        user_state=user_state,
        user_note=user_note,
        entities=es,
        metrics=ms,
        effective=None if ev is None else ev.effective,
        ineffective_reasons=[] if ev is None else list(ev.reasons),
        fine_subtype=fine_sub,
        event_tags=tags,
        impact=impact,
        in_watchlist=in_watch,
        stock_quote=quote,
        target_upside_pct=upside,
        extraction_meta=build_extraction_meta(item.content_type, fine_sub, ex, ms),
    )


def _apply_subtype_filter(q: Any, subtype: str) -> Any:
    sub = subtype.strip().lower()
    if sub == "inquiry":
        return q.where(
            or_(
                CI.content_type == "inquiry",
                CI.extracted["subtype"].astext == "inquiry",
                CI.title.op("~")(_INQUIRY_SQL_RE),
            )
        )
    if sub == "forecast":
        return q.where(
            or_(
                CI.extracted["subtype"].astext == "forecast",
                CI.title.op("~")(_FORECAST_SQL_RE),
            )
        )
    if sub == "periodic":
        return q.where(
            ~CI.title.op("~")(_INQUIRY_SQL_RE),
            ~CI.title.op("~")(_FORECAST_SQL_RE),
            or_(
                CI.extracted["subtype"].astext.in_(["report", "periodic"]),
                CI.title.op("~")(_PERIODIC_SQL_RE),
            ),
        )
    if sub == "adhoc":
        return q.where(
            CI.content_type == "announcement",
            ~CI.title.op("~")(_INQUIRY_SQL_RE),
            ~CI.title.op("~")(_FORECAST_SQL_RE),
            ~CI.title.op("~")(_PERIODIC_SQL_RE),
            or_(
                CI.extracted["subtype"].astext.is_(None),
                CI.extracted["subtype"].astext.notin_(
                    ["report", "periodic", "forecast", "inquiry"]
                ),
            ),
        )
    if sub == "broker":
        return q.where(
            CI.content_type == "report",
            or_(
                CI.extracted["subtype"].astext.is_(None),
                CI.extracted["subtype"].astext == "broker",
            ),
        )
    if sub in {"association", "third_party"}:
        return q.where(or_(CI.content_type == sub, CI.extracted["subtype"].astext == sub))
    if sub in {"central", "ministry", "local", "regulatory"}:
        return q.where(CI.content_type == "policy", CI.extracted["subtype"].astext == sub)
    if sub == "flash":
        return q.where(CI.content_type == "news")
    return q.where(CI.extracted["subtype"].astext == subtype)


async def _hydrate_rows(
    db: AsyncSession,
    rows: list[tuple[ContentItem, str | None, str | None]],
    watchlist: set[str],
    *,
    include_ineffective: bool = True,
) -> list[ContentItemOut]:
    ids = [int(item.id) for item, _, _ in rows]
    emap, mmap = await _load_maps(db, ids)
    syms: set[str] = set()
    for item, _, _ in rows:
        sym = _primary_symbol(emap.get(int(item.id), []), item.extracted or {})
        if sym:
            syms.add(sym)
    quotes = await load_latest_stock_quotes(db, syms)
    out: list[ContentItemOut] = []
    for item, st, note in rows:
        built = _build_item(
            item,
            st,
            note,
            emap.get(int(item.id), []),
            mmap.get(int(item.id), []),
            watchlist,
            quotes,
            include_ineffective=include_ineffective,
        )
        if built is not None:
            out.append(built)
    return out


async def query_content_feed(
    db: AsyncSession,
    uid: UUID,
    *,
    content_type: str | None = None,
    content_types: list[str] | None = None,
    subtype: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    symbol: str | None = None,
    content_status: ContentStatusFilter | None = None,
    watchlist_only: bool = False,
    impact: ImpactLevel | None = None,
    window: str | None = None,
    q_text: str | None = None,
    sort: str = "published_at",
    include_ineffective: bool = False,
    limit: int = 30,
    offset: int = 0,
) -> ContentFeedOut:
    watchlist = await load_user_watchlist_symbols(db, uid)
    base = select(CI, UCS.status, UCS.note).outerjoin(
        UCS, (UCS.content_id == CI.id) & (UCS.user_id == uid)
    )
    if content_types:
        base = base.where(CI.content_type.in_(content_types))
    elif content_type is not None:
        base = base.where(CI.content_type == content_type)
    if subtype is not None:
        base = _apply_subtype_filter(base, subtype)
    if symbol:
        sub = select(CE.content_id).where(CE.entity_type == "stock", CE.entity_id == symbol.strip())
        base = base.where(CI.id.in_(sub))
    elif entity_type is not None and entity_id is not None:
        sub = select(CE.content_id).where(CE.entity_type == entity_type, CE.entity_id == entity_id)
        base = base.where(CI.id.in_(sub))
    if watchlist_only:
        if not watchlist:
            return ContentFeedOut(items=[], total=0, limit=limit, offset=offset, has_more=False)
        wsub = select(CE.content_id).where(
            CE.entity_type == "stock", CE.entity_id.in_(list(watchlist))
        )
        base = base.where(CI.id.in_(wsub))
    if content_status == "new":
        base = base.where(or_(UCS.status.is_(None), UCS.status == "new"))
    elif content_status is not None:
        base = base.where(UCS.status == content_status)
    if window and window in _WINDOW_DAYS:
        cutoff = datetime.now(_SH) - timedelta(days=_WINDOW_DAYS[window])
        base = base.where(CI.published_at >= cutoff)
    if q_text and q_text.strip():
        pat = f"%{q_text.strip()}%"
        base = base.where(
            or_(
                CI.title.ilike(pat),
                CI.publisher.ilike(pat),
                CI.extracted["sec_code"].astext.ilike(pat),
                CI.extracted["stock_code"].astext.ilike(pat),
                CI.extracted["sec_name"].astext.ilike(pat),
                CI.extracted["stock_name"].astext.ilike(pat),
                CI.extracted["industry"].astext.ilike(pat),
            )
        )

    total = int((await db.execute(select(func.count()).select_from(base.subquery()))).scalar_one())

    if sort == "priority":
        tier_rank = case(
            (CI.publisher_tier == "legal", 4),
            (CI.publisher_tier == "official", 3),
            (CI.publisher_tier == "sellside", 2),
            else_=1,
        )
        day_bucket = func.date_trunc("day", CI.published_at)
        ordered = base.order_by(
            day_bucket.desc(), tier_rank.desc(), CI.published_at.desc(), CI.id.desc()
        )
    else:
        ordered = base.order_by(CI.published_at.desc(), CI.id.desc())

    # Fetch a slightly larger slice when post-filtering by report effectiveness or impact
    overfetch = (
        min(limit * 3, 180)
        if (impact is not None or (not include_ineffective and content_type in {None, "report"}))
        else limit
    )
    raw_rows = list((await db.execute(ordered.limit(overfetch + 1).offset(offset))).all())
    hydrated = await _hydrate_rows(
        db,
        [(r[0], r[1], r[2]) for r in raw_rows],
        watchlist,
        include_ineffective=include_ineffective,
    )
    if impact is not None:
        hydrated = [item for item in hydrated if item.impact == impact]
    has_more = len(hydrated) > limit or (offset + len(raw_rows) < total)
    page_items = hydrated[:limit]
    as_of = page_items[0].published_at if page_items else None
    return ContentFeedOut(
        items=page_items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=has_more,
        as_of=as_of,
    )


async def get_content_item(db: AsyncSession, uid: UUID, content_id: int) -> ContentItemOut | None:
    item = (await db.execute(select(CI).where(CI.id == content_id))).scalar_one_or_none()
    if item is None:
        return None
    row = await content_repo.get_user_state(db, uid, content_id)
    watchlist = await load_user_watchlist_symbols(db, uid)
    hydrated = await _hydrate_rows(
        db,
        [(item, row.status if row else None, row.note if row else None)],
        watchlist,
        include_ineffective=True,
    )
    return hydrated[0] if hydrated else None


async def get_content_context(
    db: AsyncSession, uid: UUID, content_id: int
) -> ContentContextOut | None:
    built = await get_content_item(db, uid, content_id)
    if built is None:
        return None

    spans: list[dict[str, Any]] = [
        {
            "metric_key": m.metric_key,
            "period": m.period,
            "value": m.value,
            "value_text": m.value_text,
            "unit": m.unit,
            **(m.source_span or {}),
        }
        for m in built.metrics
        if m.source_span
    ]
    sym = _primary_symbol(built.entities, built.extracted)
    timeline: list[TimelineEventOut] = []
    peer_summary: PeerReportSummaryOut | None = None

    if sym:
        since_dt = datetime.now(_SH) - timedelta(days=30)
        since_d = since_dt.date()
        rel_q = (
            select(CI)
            .join(CE, CE.content_id == CI.id)
            .where(
                CE.entity_type == "stock",
                CE.entity_id == sym,
                CI.id != content_id,
                CI.published_at >= since_dt,
            )
            .order_by(CI.published_at.desc())
            .limit(10)
        )
        for r in (await db.execute(rel_q)).scalars().all():
            fsub = classify_fine_subtype(r.content_type, r.title, r.extracted)
            kind = (
                r.content_type
                if r.content_type in {"announcement", "report", "policy", "news"}
                else "announcement"
            )
            timeline.append(
                TimelineEventOut(
                    kind=kind,  # type: ignore[arg-type]
                    occurred_at=r.published_at.isoformat(),
                    title=r.title,
                    tag=fsub,
                    content_id=int(r.id),
                    url=r.url,
                )
            )
        dt_q = (
            select(DT)
            .where(func.split_part(DT.ts_code, ".", 1) == sym, DT.trade_date >= since_d)
            .order_by(DT.trade_date.desc())
            .limit(4)
        )
        for drow in (await db.execute(dt_q)).scalars().all():
            net_wan = round(drow.net_amount / 1e4, 1) if drow.net_amount is not None else None
            tag = f"龙虎榜 净买 {net_wan}万" if net_wan is not None else "龙虎榜"
            timeline.append(
                TimelineEventOut(
                    kind="dragon_tiger",
                    occurred_at=drow.trade_date.isoformat(),
                    title=drow.reason,
                    tag=tag,
                )
            )
        bt_q = (
            select(BT.trade_date, func.count().label("cnt"), func.sum(BT.amount).label("amt"))
            .where(func.split_part(BT.ts_code, ".", 1) == sym, BT.trade_date >= since_d)
            .group_by(BT.trade_date)
            .order_by(BT.trade_date.desc())
            .limit(4)
        )
        for td, cnt, amt in (await db.execute(bt_q)).all():
            amt_txt = f"{round(float(amt), 1)}万" if amt is not None else "--"
            timeline.append(
                TimelineEventOut(
                    kind="block_trade",
                    occurred_at=td.isoformat(),
                    title=f"大宗交易 {cnt} 笔，合计 {amt_txt}",
                    tag="大宗交易",
                )
            )
        timeline.sort(key=lambda e: e.occurred_at, reverse=True)
        timeline = timeline[:12]

        # 30-day peer report consensus summary for this stock
        rep_q = (
            select(CI.id)
            .join(CE, CE.content_id == CI.id)
            .where(
                CI.content_type == "report",
                CE.entity_type == "stock",
                CE.entity_id == sym,
                CI.published_at >= since_dt,
            )
            .limit(80)
        )
        rep_ids = [int(i) for i in (await db.execute(rep_q)).scalars().all()]
        if rep_ids:
            rm_q = select(CM).where(
                CM.content_id.in_(rep_ids), CM.metric_key.in_(["rating", "target_price"])
            )
            rating_counts: Counter[str] = Counter()
            tps: list[float] = []
            for m in (await db.execute(rm_q)).scalars().all():
                if m.metric_key == "rating" and m.value_text:
                    rating_counts[m.value_text.strip()] += 1
                elif m.metric_key == "target_price" and m.value is not None:
                    tps.append(float(m.value))
            peer_summary = PeerReportSummaryOut(
                symbol=sym,
                window_days=30,
                report_count=len(rep_ids),
                ratings=dict(rating_counts),
                avg_target_price=round(sum(tps) / len(tps), 2) if tps else None,
                min_target_price=round(min(tps), 2) if tps else None,
                max_target_price=round(max(tps), 2) if tps else None,
            )

    return ContentContextOut(
        item=built,
        source_spans=spans,
        stock_snapshot=built.stock_quote,
        related_timeline=timeline,
        peer_reports=peer_summary,
    )


async def load_sources_freshness(db: AsyncSession) -> list[SourceFreshnessOut]:
    sql = text(
        """
        SELECT source_name, content_type,
               count(*)::int AS cnt,
               max(published_at) AS max_pub,
               max(ingested_at) AS max_ing,
               percentile_cont(0.5) WITHIN GROUP (
                   ORDER BY GREATEST(0, EXTRACT(EPOCH FROM (ingested_at - published_at)))
               ) AS med_lag
        FROM content_items
        GROUP BY source_name, content_type
        ORDER BY max_pub DESC NULLS LAST
        """
    )
    rows = (await db.execute(sql)).all()
    return [
        SourceFreshnessOut(
            source_name=r[0],
            content_type=r[1],
            item_count=int(r[2]),
            latest_published_at=r[3],
            latest_ingested_at=r[4],
            median_lag_sec=int(r[5]) if r[5] is not None else None,
        )
        for r in rows
    ]


async def get_nav_summary(db: AsyncSession, uid: UUID) -> ContentNavSummaryOut:
    watchlist = await load_user_watchlist_symbols(db, uid)
    today_cut = datetime.now(_SH).replace(hour=0, minute=0, second=0, microsecond=0)
    channel_sql = text(
        f"""
        WITH classified AS (
            SELECT ci.id, ci.content_type, ci.published_at,
                   CASE
                     WHEN ci.content_type = 'announcement' THEN
                       CASE
                         WHEN ci.extracted->>'subtype' IN ('periodic','adhoc','forecast','inquiry')
                           THEN 'ann_' || (ci.extracted->>'subtype')
                         WHEN ci.title ~ '{_INQUIRY_SQL_RE}' THEN 'ann_inquiry'
                         WHEN ci.title ~ '{_FORECAST_SQL_RE}' THEN 'ann_forecast'
                         WHEN ci.extracted->>'subtype' = 'report' OR ci.title ~ '{_PERIODIC_SQL_RE}'
                           THEN 'ann_periodic'
                         ELSE 'ann_adhoc'
                       END
                     WHEN ci.content_type = 'report' THEN
                       'res_' || COALESCE(NULLIF(ci.extracted->>'subtype', ''), 'broker')
                     WHEN ci.content_type IN ('association', 'third_party') THEN
                       'res_' || ci.content_type
                     WHEN ci.content_type = 'policy' THEN
                       'pol_' || COALESCE(NULLIF(ci.extracted->>'subtype', ''), 'ministry')
                     WHEN ci.content_type = 'news' THEN 'mkt_flash'
                     ELSE ci.content_type
                   END AS ch_key,
                   ucs.status AS u_status
            FROM content_items ci
            LEFT JOIN user_content_state ucs
              ON ucs.content_id = ci.id AND ucs.user_id = :uid
        )
        SELECT ch_key,
               count(*)::int AS total,
               count(*) FILTER (WHERE u_status IS NULL OR u_status = 'new')::int AS unread,
               count(*) FILTER (WHERE published_at >= :today_cut)::int AS today_cnt
        FROM classified
        GROUP BY ch_key
        """
    )
    ch_rows = (await db.execute(channel_sql, {"uid": uid, "today_cut": today_cut})).all()
    channels = {
        r[0]: NavChannelCountOut(key=r[0], total=int(r[1]), unread=int(r[2]), today=int(r[3]))
        for r in ch_rows
    }

    # Aggregate parent totals for convenience
    for parent, prefix in (("announcements", "ann_"), ("policy", "pol_"), ("research", "res_")):
        kids = [v for k, v in channels.items() if k.startswith(prefix)]
        channels[parent] = NavChannelCountOut(
            key=parent,
            total=sum(k.total for k in kids),
            unread=sum(k.unread for k in kids),
            today=sum(k.today for k in kids),
        )

    # Personal state counts
    st_rows = (
        await db.execute(
            select(UCS.status, func.count()).where(UCS.user_id == uid).group_by(UCS.status)
        )
    ).all()
    st_map = {str(s): int(c) for s, c in st_rows}

    watch_hits = watch_unread = 0
    if watchlist:
        wq = (
            select(
                func.count(func.distinct(CI.id)),
                func.count(func.distinct(CI.id)).filter(
                    or_(UCS.status.is_(None), UCS.status == "new")
                ),
            )
            .select_from(CI)
            .join(CE, CE.content_id == CI.id)
            .outerjoin(UCS, (UCS.content_id == CI.id) & (UCS.user_id == uid))
            .where(CE.entity_type == "stock", CE.entity_id.in_(list(watchlist)))
        )
        wh, wu = (await db.execute(wq)).one()
        watch_hits, watch_unread = int(wh or 0), int(wu or 0)

    sources = await load_sources_freshness(db)
    as_of = max((s.latest_published_at for s in sources if s.latest_published_at), default=None)

    dt_max = (await db.execute(select(func.max(DT.trade_date)))).scalar_one_or_none()
    dt_badge = MarketBoardBadgeOut()
    if dt_max is not None:
        dt_cnt = int(
            (await db.execute(select(func.count()).where(DT.trade_date == dt_max))).scalar_one()
        )
        dt_w = (
            int(
                (
                    await db.execute(
                        select(func.count(func.distinct(DT.ts_code))).where(
                            DT.trade_date == dt_max,
                            func.split_part(DT.ts_code, ".", 1).in_(list(watchlist)),
                        )
                    )
                ).scalar_one()
            )
            if watchlist
            else 0
        )
        dt_badge = MarketBoardBadgeOut(
            latest_date=dt_max.isoformat(), row_count=dt_cnt, watchlist_hits=dt_w
        )

    bt_max = (await db.execute(select(func.max(BT.trade_date)))).scalar_one_or_none()
    bt_badge = MarketBoardBadgeOut()
    if bt_max is not None:
        bt_cnt = int(
            (
                await db.execute(
                    select(func.count(func.distinct(BT.ts_code))).where(BT.trade_date == bt_max)
                )
            ).scalar_one()
        )
        bt_w = (
            int(
                (
                    await db.execute(
                        select(func.count(func.distinct(BT.ts_code))).where(
                            BT.trade_date == bt_max,
                            func.split_part(BT.ts_code, ".", 1).in_(list(watchlist)),
                        )
                    )
                ).scalar_one()
            )
            if watchlist
            else 0
        )
        bt_badge = MarketBoardBadgeOut(
            latest_date=bt_max.isoformat(), row_count=bt_cnt, watchlist_hits=bt_w
        )

    return ContentNavSummaryOut(
        as_of=as_of,
        watchlist_hits=watch_hits,
        watchlist_unread=watch_unread,
        processed_count=st_map.get("processed", 0),
        archived_count=st_map.get("archived", 0),
        channels=channels,
        sources=sources,
        dragon_tiger=dt_badge,
        block_trades=bt_badge,
    )


async def get_brief(db: AsyncSession, uid: UUID) -> ContentBriefOut:
    watchlist = await load_user_watchlist_symbols(db, uid)
    nav = await get_nav_summary(db, uid)

    watch_feed = (
        await query_content_feed(db, uid, watchlist_only=True, sort="priority", limit=6)
        if watchlist
        else ContentFeedOut()
    )
    ann_feed = await query_content_feed(
        db, uid, content_type="announcement", impact="high", sort="published_at", limit=6
    )
    rep_feed = await query_content_feed(
        db, uid, content_type="report", include_ineffective=False, sort="published_at", limit=6
    )
    pol_feed = await query_content_feed(
        db, uid, content_type="policy", sort="published_at", limit=4
    )

    dt_top: list[BriefDragonTigerTopOut] = []
    if nav.dragon_tiger.latest_date:
        td = date.fromisoformat(nav.dragon_tiger.latest_date)
        rows = (
            (
                await db.execute(
                    select(DT)
                    .where(DT.trade_date == td)
                    .order_by(desc(DT.net_amount).nullslast())
                    .limit(5)
                )
            )
            .scalars()
            .all()
        )
        for r in rows:
            sym = r.ts_code.split(".")[0]
            dt_top.append(
                BriefDragonTigerTopOut(
                    symbol=sym,
                    name=r.name,
                    trade_date=r.trade_date.isoformat(),
                    close=r.close,
                    pct_change=r.pct_change,
                    net_amount=r.net_amount,
                    reason=r.reason,
                    in_watchlist=sym in watchlist,
                )
            )

    bt_top: list[BriefBlockTradeTopOut] = []
    if nav.block_trades.latest_date:
        td = date.fromisoformat(nav.block_trades.latest_date)
        agg_q = (
            select(
                BT.ts_code,
                func.count().label("cnt"),
                func.sum(BT.amount).label("amt"),
                func.avg(BT.price).label("avg_p"),
                func.bool_or(BT.buyer.ilike("%机构专用%")).label("inst"),
            )
            .where(BT.trade_date == td)
            .group_by(BT.ts_code)
            .order_by(desc("amt").nullslast())
            .limit(5)
        )
        bt_rows = (await db.execute(agg_q)).all()
        bt_syms = {str(r[0]).split(".")[0] for r in bt_rows}
        quotes = await load_latest_stock_quotes(db, bt_syms)
        for ts_code, cnt, amt, avg_p, inst in bt_rows:
            sym = str(ts_code).split(".")[0]
            qobj = quotes.get(sym)
            disc: float | None = None
            if qobj and qobj.close and qobj.close > 0 and avg_p is not None:
                disc = round((float(avg_p) - qobj.close) / qobj.close * 100.0, 2)
            bt_top.append(
                BriefBlockTradeTopOut(
                    symbol=sym,
                    name=qobj.name if qobj else None,
                    trade_date=td.isoformat(),
                    amount=float(amt) if amt is not None else None,
                    discount_pct=disc,
                    deal_count=int(cnt),
                    inst_buyer=bool(inst),
                    in_watchlist=sym in watchlist,
                )
            )

    ann_ch = nav.channels.get("ann_inquiry", NavChannelCountOut(key="ann_inquiry")).total
    ann_fc = nav.channels.get("ann_forecast", NavChannelCountOut(key="ann_forecast")).total
    ann_pd = nav.channels.get("ann_periodic", NavChannelCountOut(key="ann_periodic")).total
    kpis = BriefKpisOut(
        watchlist_hits=nav.watchlist_hits,
        announcement_high_count=ann_ch + ann_fc + ann_pd,
        effective_report_count=nav.channels.get(
            "research", NavChannelCountOut(key="research")
        ).total,
        policy_count=nav.channels.get("policy", NavChannelCountOut(key="policy")).total,
        flash_count=nav.channels.get("mkt_flash", NavChannelCountOut(key="mkt_flash")).total,
        dragon_tiger_count=nav.dragon_tiger.row_count,
        block_trade_count=nav.block_trades.row_count,
    )

    return ContentBriefOut(
        as_of=nav.as_of,
        kpis=kpis,
        watchlist_items=watch_feed.items,
        announcement_highlights=ann_feed.items,
        report_highlights=rep_feed.items,
        policy_highlights=pol_feed.items,
        dragon_tiger_top=dt_top,
        block_trade_top=bt_top,
        sources=nav.sources,
    )


async def batch_update_state(
    db: AsyncSession, uid: UUID, ids: list[int], status: ContentStateStatus
) -> int:
    existing_ids = list((await db.execute(select(CI.id).where(CI.id.in_(ids)))).scalars().all())
    for cid in existing_ids:
        await content_repo.upsert_user_state(db, uid, int(cid), status)
    return len(existing_ids)
