"""东财券商研报 → 内容事实层（只存链接，带 source_span，写入去重标记 superseded_by）。"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from datetime import date
from typing import Any

from sqlalchemy import select

from app.core.providers.eastmoney_report_client import EastmoneyReportClient
from app.models.content import ContentItem
from app.repositories import content_repo
from app.services.universe_ingest import AnyDict, Sess, content_metric_row, upsert_content_batch

logger = logging.getLogger(__name__)
CONTENT_TYPE, SOURCE_NAME, PUBLISHER_TIER = "report", "eastmoney_report", "sellside"
_STOCK_CODE_RE = re.compile(r"^\d{6}$")
_EPS_COLS = ((0, "eps_this_year"), (1, "eps_next_year"), (2, "eps_next_two_year"))
_PE_COLS = ((0, "pe_this_year"), (1, "pe_next_year"), (2, "pe_next_two_year"))


def _raw_hash(sid: str) -> str:
    return hashlib.sha256(f"eastmoney_report:{sid}".encode()).hexdigest()


def _text(v: Any) -> str | None:
    return (s if (s := str(v).strip()) else None) if v is not None else None


def _numeric(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        n = float(v)
        return None if math.isnan(n) else n
    except (TypeError, ValueError):
        return None


def _metric_rows(row: AnyDict, cid: int) -> tuple[list[AnyDict], list[str]]:
    yr, code = row["published_at"].year, row["stock_code"]
    q = [
        f"rating={_text(row.get('rating')) or ''}",
        f"target_price={_text(row.get('target_price')) or ''}",
    ]
    q += [f"eps_{yr + off}={_text(row.get(col)) or ''}" for off, col in _EPS_COLS]
    span = {
        "kind": "structured",
        "table": "eastmoney_report_list",
        "key": row["source_item_id"],
        "quote": ";".join(q),
    }
    metrics, missing = [], []
    if (r_val := _text(row.get("rating"))) is not None:
        metrics.append(content_metric_row(cid, code, "rating", span, txt=r_val))
    else:
        missing.append("rating")
    if (rc := row.get("rating_change")) is not None and _text(rc) is not None:
        num = _numeric(rc)
        txt = None if num is not None else _text(rc)
        metrics.append(content_metric_row(cid, code, "rating_change", span, val=num, txt=txt))
    else:
        missing.append("rating_change")
    if (tp := _numeric(row.get("target_price"))) is not None:
        metrics.append(content_metric_row(cid, code, "target_price", span, val=tp, unit="CNY"))
    else:
        missing.append("target_price")
    for key, cols, unit in (("eps_forecast", _EPS_COLS, "CNY"), ("pe_forecast", _PE_COLS, "x")):
        vals = [(off, val) for off, col in cols if (val := _numeric(row.get(col))) is not None]
        if vals:
            metrics += [
                content_metric_row(cid, code, key, span, val=v, period=f"{yr + o}E", unit=unit)
                for o, v in vals
            ]
        else:
            missing.append(key)
    return metrics, missing


async def _mark_superseded(db: Sess, cid: int, row: AnyDict) -> None:
    rc, ext = row.get("rating_change"), row["extracted"]
    pub, code = ext.get("org_name"), ext.get("stock_code")
    if rc is None or pub is None or code is None:
        return
    ci = ContentItem
    q = select(ci).where(
        ci.content_type == CONTENT_TYPE,
        ci.source_name == SOURCE_NAME,
        ci.publisher == pub,
        ci.extracted["stock_code"].astext == code,
        ci.extracted["rating_change"].astext == str(rc),
        ci.id != cid,
    )
    others = list(
        (await db.execute(q.order_by(ci.published_at.desc(), ci.id.desc()))).scalars().all()
    )
    if not others:
        return
    cur = (await db.execute(select(ci).where(ci.id == cid))).scalar_one()
    latest = others[0]
    if (cur.published_at, cur.id) >= (latest.published_at, latest.id):
        for o in others:
            o.extracted = {**(o.extracted or {}), "superseded_by": cur.id}
    else:
        cur.extracted = {**(cur.extracted or {}), "superseded_by": latest.id}
    await db.flush()


async def ingest_research_reports(
    db: Sess,
    begin_date: date,
    end_date: date,
    *,
    client: Any | None = None,
    page_size: int = 100,
    max_pages: int = 50,
) -> dict[str, int]:
    rows = await (client or EastmoneyReportClient()).fetch_reports(
        begin_date, end_date, page_size=page_size, max_pages=max_pages
    )
    content_rows, payloads, seen, skipped = [], [], set(), 0
    for r in rows:
        rc = r.get("stock_code")
        sc = (
            None
            if (rc is None or isinstance(rc, bool))
            else (f"{rc:06d}" if isinstance(rc, int) else str(rc).strip())
        )
        code = sc if (sc and _STOCK_CODE_RE.match(sc)) else None
        sid, pdf, title = (
            _text(r.get("source_item_id")),
            _text(r.get("pdf_url")),
            _text(r.get("title")),
        )
        if None in (sid, code, pdf, title, r.get("published_at")):
            skipped += 1
            logger.warning(
                f"skip eastmoney report row: {r.get('source_item_id')} {rc} {r.get('title')}"
            )
            continue
        assert sid is not None and code is not None and pdf is not None and title is not None
        if sid in seen:
            continue
        seen.add(sid)
        p = {**r, "source_item_id": sid, "stock_code": code, "pdf_url": pdf, "title": title}
        payloads.append(p)
        ext = {
            "source_item_id": sid,
            "stock_code": code,
            "stock_name": _text(p.get("stock_name")),
            "org_name": _text(p.get("org_name")),
            "industry": _text(p.get("industry")),
            "industry_code": p.get("industry_code"),
            "rating_change": p.get("rating_change"),
            "core_view_status": "not_extracted",
        }
        base: AnyDict = {
            "content_type": CONTENT_TYPE,
            "source_name": SOURCE_NAME,
            "publisher_tier": PUBLISHER_TIER,
        }
        content_rows.append(
            {
                **base,
                "publisher": ext["org_name"],
                "title": title,
                "published_at": p["published_at"],
                "url": pdf,
                "raw_hash": _raw_hash(sid),
                "extracted": ext,
            }
        )
    inserted, ids_by_hash = await upsert_content_batch(db, content_rows, SOURCE_NAME)
    for p, crow in zip(payloads, content_rows, strict=True):
        if (cid := ids_by_hash.get(crow["raw_hash"])) is None:
            continue
        ents: list[tuple[str, str]] = [("stock", p["stock_code"])]
        if ind := _text(p.get("industry")):
            ents.append(("industry", ind))
        await content_repo.insert_content_entities(db, cid, list(dict.fromkeys(ents)))
        metrics, missing = _metric_rows(p, cid)
        await content_repo.upsert_content_metrics(db, metrics)
        if missing:
            cur = (await db.execute(select(ContentItem).where(ContentItem.id == cid))).scalar_one()
            cur.extracted = {**(cur.extracted or {}), "missing_reason": ",".join(missing)}
            await db.flush()
        await _mark_superseded(db, cid, {**p, "extracted": crow["extracted"]})
    logger.info(f"ingest_reports {begin_date}~{end_date} n={len(rows)} ins={inserted} sk={skipped}")
    return {"fetched": len(rows), "inserted": inserted, "skipped": skipped}
