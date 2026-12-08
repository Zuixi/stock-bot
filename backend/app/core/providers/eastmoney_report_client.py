"""Eastmoney research-report list client (reportapi.eastmoney.com)."""

from __future__ import annotations

import asyncio
import inspect
import logging
import math
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.core.providers._http import UA, safe_float

logger = logging.getLogger(__name__)
_REPORT_URL = "http://reportapi.eastmoney.com/report/list"
_PDF_URL_TPL = "https://pdf.dfcfw.com/pdf/H3_{info_code}_1.pdf?{encode_url}"
_SHANGHAI = ZoneInfo("Asia/Shanghai")
_HEADERS = {"User-Agent": UA, "Referer": "http://data.eastmoney.com/report/"}
_EMPTY_NUMERIC = frozenset({"", "nan", "None", "null", "-", "--"})
_PRED_MAP = [
    (f"{p}_{y}_year", f"predict{Y}Year{P}")
    for p, P in (("eps", "Eps"), ("pe", "Pe"))
    for y, Y in (("this", "This"), ("next", "Next"), ("next_two", "NextTwo"))
]
_BASE_PARAMS = dict(
    qType="0",
    industryCode="*",
    industry="*",
    rating="",
    ratingChange="",
    orgCode="",
    code="*",
    rcode="",
    p="1",
)
_COPY_FIELDS = "title:title stock_code:stockCode stock_name:stockName rating:emRatingName industry:indvInduName industry_code:indvInduCode researcher:researcher".split()  # noqa: E501


def _num(v: Any) -> float | None:
    if v is None or (isinstance(v, str) and v.strip() in _EMPTY_NUMERIC):
        return None
    n = safe_float(v)
    return None if n is None or math.isnan(n) else n


def _int_or_raw(v: Any) -> int | str | None:
    if (n := _num(v)) is not None and n.is_integer():
        return int(n)
    return s if isinstance(v, str) and (s := v.strip()) and s not in _EMPTY_NUMERIC else None


def _parse_publish_date(v: Any) -> datetime | None:
    if not isinstance(v, str) or len(v) < 10:
        return None
    try:
        d = date.fromisoformat(v[:10])
    except ValueError:
        logger.warning("eastmoney report: unparsable publishDate %r", v)
        return None
    return datetime(d.year, d.month, d.day, tzinfo=_SHANGHAI)


def _map_record(r: dict[str, Any]) -> dict[str, Any] | None:
    ic = r.get("infoCode")
    if ic is None or not (sid := str(ic).strip()):
        return None
    tp, enc = r.get("indvAimPriceT"), r.get("encodeUrl")
    enc_s = enc.strip() if isinstance(enc, str) and enc.strip() else ""
    return {
        "source_item_id": sid,
        **{k: r.get(src) for k, src in (p.split(":") for p in _COPY_FIELDS)},
        "org_name": r.get("orgSName") or r.get("orgName"),
        "published_at": _parse_publish_date(r.get("publishDate")),
        "rating_change": _int_or_raw(r.get("ratingChange")),
        "target_price": _num(tp if tp not in (None, "") else r.get("indvAimPriceL")),
        **{k: _num(r.get(src)) for k, src in _PRED_MAP},
        "pdf_url": _PDF_URL_TPL.format(info_code=sid, encode_url=enc_s) if enc_s else None,
    }


class EastmoneyReportClient:
    """Async client for the Eastmoney sell-side research-report list."""

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        timeout: float = 20.0,
        retries: int = 3,
        backoff: float = 0.4,
        report_url: str = _REPORT_URL,
    ) -> None:
        self._client, self._owns = client, client is None
        self._timeout, self._retries, self._backoff = timeout, max(1, retries), backoff
        self._url = report_url

    async def __aenter__(self) -> EastmoneyReportClient:
        self._ensure_client()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None or getattr(self._client, "is_closed", False):
            self._client = httpx.AsyncClient(timeout=self._timeout, follow_redirects=True)
            self._owns = True
        return self._client

    async def aclose(self) -> None:
        if self._owns:
            if self._client is not None and not getattr(self._client, "is_closed", False):
                await self._client.aclose()
            self._client, self._owns = None, False

    async def _get_page(
        self, page: int, begin_date: date, end_date: date, page_size: int
    ) -> dict[str, Any]:
        params = {
            **_BASE_PARAMS,
            "pageSize": str(page_size),
            "pageNo": str(page),
            "pageNum": str(page),
            "beginTime": begin_date.isoformat(),
            "endTime": end_date.isoformat(),
        }
        client, last_err = self._ensure_client(), None
        for attempt in range(1, self._retries + 1):
            try:
                resp = await client.get(self._url, params=params, headers=_HEADERS)
                if (raiser := getattr(resp, "raise_for_status", None)) is not None:
                    if inspect.isawaitable(raised := raiser()):
                        await raised
                if not isinstance(payload := resp.json(), dict):
                    raise ValueError(f"unexpected payload type: {type(payload)!r}")
                return payload
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                logger.warning("em report p%s %s/%s failed: %s", page, attempt, self._retries, exc)
                if attempt < self._retries:
                    await asyncio.sleep(self._backoff * attempt)
        raise RuntimeError(
            f"em report p{page} failed after {self._retries} attempts: {last_err}"
        ) from last_err  # noqa: E501

    async def fetch_reports(
        self, begin_date: date, end_date: date, *, page_size: int = 100, max_pages: int = 50
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()
        skipped = hits = 0
        for page in range(1, max_pages + 1):
            payload = await self._get_page(page, begin_date, end_date, page_size)
            try:
                hits = int(payload["hits"]) if payload.get("hits") is not None else 0
            except (TypeError, ValueError):
                hits = 0
            if not (records := payload.get("data") or []):
                break
            for rec in records:
                if not isinstance(rec, dict):
                    continue
                if (mapped := _map_record(rec)) is None:
                    skipped += 1
                    logger.warning(
                        "em report: skipping record without infoCode: %r", rec.get("title")
                    )
                elif (sid := mapped["source_item_id"]) in seen:
                    logger.warning("em report: duplicate infoCode %s skipped", sid)
                else:
                    seen.add(sid)
                    rows.append(mapped)
            if (hits and len(rows) + skipped >= hits) or len(records) < page_size:
                break
        if hits > len(rows) + skipped:
            msg = f"em report truncated: hits={hits} fetched={len(rows)} skipped={skipped} (max={max_pages})"  # noqa: E501
            raise RuntimeError(msg)
        return rows
