"""上交所指数云行情（JSONP）盘中快照采集与回补服务。"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from datetime import date, datetime, timedelta
from typing import cast

import httpx

from app.core.database import async_session_factory
from app.repositories import sse_index_repo
from app.services.universe_ingest import AnyDict

logger = logging.getLogger(__name__)
BASE_URL = "https://yunhq.sse.com.cn:32042/v1/csip/list/self/"
INDEX_CODES = (
    "000001_000002_000003_000009_000010_000016_000017_000020"
    "_000043_000044_000045_000046_000047_000090_000132_000133"
    "_000155_000680_000681_000688_000698_000699_950580"
)
SELECT_FIELDS = "prev_close,open,high,low,last,chg_rate,code,name"
JQUERY_VERSION, FIELD_NAMES = "3.7.1", tuple(SELECT_FIELDS.split(","))
MAX_RETRIES, INTERVAL_MINUTES = 3, 10
TRADE_START_HOUR, TRADE_START_MIN, TRADE_END_HOUR, TRADE_END_MIN = 9, 30, 15, 0
_UA_PLAT = ("Windows NT 10.0; Win64; x64", "Macintosh; Intel Mac OS X 10_15_7", "X11; Linux x86_64")
USER_AGENTS = [
    f"Mozilla/5.0 ({p}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{v}.0.0.0 Safari/537.36"
    for p in _UA_PLAT
    for v in (125, 124, 123)
] + [f"Mozilla/5.0 ({p}; rv:126.0) Gecko/20100101 Firefox/126.0" for p in _UA_PLAT]
_BASE_HEADERS = {
    "Referer": "https://yunhq.sse.com.cn/",
    "Accept": "*/*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
}
_http_client: httpx.AsyncClient | None = None


def _get_http_client() -> httpx.AsyncClient:
    global _http_client  # noqa: PLW0603
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=15, follow_redirects=True, verify=False)  # noqa: S501
    return _http_client


async def close_http_client() -> None:
    global _http_client  # noqa: PLW0603
    if _http_client and not _http_client.is_closed:
        await _http_client.aclose()
        _http_client = None


async def fetch_snapshot(
    timestamp_ms: int | None = None, collect_time_override: datetime | None = None
) -> list[AnyDict]:
    cb = "jQuery" + re.sub(r"\D", "", JQUERY_VERSION + str(random.random()))
    ts = int(time.time() * 1000) if timestamp_ms is None else timestamp_ms
    params: dict[str, str | int] = {"callback": cb, "select": SELECT_FIELDS, "_": ts}
    client, url, last_exc = _get_http_client(), BASE_URL + INDEX_CODES, None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            hdrs = {"User-Agent": random.choice(USER_AGENTS), **_BASE_HEADERS}
            resp = await client.get(url, params=params, headers=hdrs)
            resp.raise_for_status()
            if not (m := re.search(r"jQuery[\d_]+\((.+)\)$", resp.text, re.DOTALL)):
                raise ValueError(f"Cannot parse JSONP response: {resp.text[:200]}")
            if not (raw_list := cast(AnyDict, json.loads(m.group(1))).get("list", [])):
                logger.warning("SSE returned empty list (market may be closed)")
                return []
            ct = collect_time_override or datetime.now()
            td = ct.date() if isinstance(ct, datetime) else ct
            recs = [
                {
                    **dict(zip(FIELD_NAMES, it)),
                    "code": str(it[6]),
                    "name": str(it[7]),
                    "trade_date": td,
                    "collect_time": ct,
                }
                for it in raw_list
                if len(it) >= len(FIELD_NAMES)
            ]
            logger.info(f"Fetched {len(recs)} index snapshots")
            return recs
        except (httpx.HTTPError, ValueError, json.JSONDecodeError) as exc:
            last_exc = exc
            if attempt < MAX_RETRIES:
                await asyncio.sleep(2**attempt + random.uniform(0, 1))
            else:
                logger.error(f"SSE request failed after {MAX_RETRIES} attempts: {exc}")
    raise RuntimeError(f"SSE fetch failed after {MAX_RETRIES} retries") from last_exc


async def fetch_and_save(timestamp_ms: int | None = None) -> int:
    if not (recs := await fetch_snapshot(timestamp_ms=timestamp_ms)):
        return 0
    async with async_session_factory() as db:
        cnt = await sse_index_repo.bulk_upsert_snapshots(db, recs)
        await db.commit()
    return cnt


async def batch_backfill(start_date: date, end_date: date) -> int:
    span = (end_date - start_date).days + 1
    days = [d for i in range(span) if (d := start_date + timedelta(days=i)).weekday() < 5]
    total = 0
    for d_i, day in enumerate(days, 1):
        s = datetime(day.year, day.month, day.day, TRADE_START_HOUR, TRADE_START_MIN)
        e = datetime(day.year, day.month, day.day, TRADE_END_HOUR, TRADE_END_MIN)
        n_steps = int((e - s).total_seconds() // (INTERVAL_MINUTES * 60)) + 1
        times = [s + timedelta(minutes=i * INTERVAL_MINUTES) for i in range(n_steps)]
        for t_i, ct in enumerate(times, 1):
            try:
                if recs := await fetch_snapshot(int(ct.timestamp() * 1000), ct):
                    async with async_session_factory() as db:
                        total += await sse_index_repo.bulk_upsert_snapshots(db, recs)
                        await db.commit()
            except Exception:
                logger.exception(f"  [{day} {ct:%H:%M}] fetch failed, skipping")
            if t_i < len(times) or d_i < len(days):
                await asyncio.sleep(random.uniform(2, 6))
    logger.info(f"Backfill complete: {total} total rows saved")
    return total
