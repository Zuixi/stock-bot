"""Sina Finance US index quotes client (hq.sinajs.cn)."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from app.core.providers._http import UA, AsyncThrottle, safe_float

logger = logging.getLogger(__name__)
_SINA_BASE, _TIMEOUT_SECONDS = "https://hq.sinajs.cn/", 8.0
_HEADERS = {"User-Agent": UA, "Referer": "https://finance.sina.com.cn/"}
_throttle = AsyncThrottle(0.3)


def parse_sina_index_quote(text: str) -> dict[str, dict[str, Any]]:
    quotes: dict[str, dict[str, Any]] = {}
    for raw in text.splitlines():
        if not (line := raw.strip()).startswith("var hq_str_"):
            continue
        head, _, payload = line.partition("=")
        code, parts = head[11:].strip(), payload.strip().rstrip(";").strip('"').split(",")
        if len(parts) < 5:
            continue
        quotes[code] = {
            "code": code,
            "name": parts[0],
            "price": safe_float(parts[1]),
            "pct_change": safe_float(parts[2]),
            "quote_time": parts[3] or None,
            "change": safe_float(parts[4]),
        }
    return quotes


async def fetch_index_quotes(codes: list[str]) -> dict[str, dict[str, Any]]:
    if not codes:
        return {}
    await _throttle.wait()
    url = f"{_SINA_BASE}rn={int(time.time() * 1000)}&list={','.join(codes)}"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as c:
            resp = await c.get(url, headers=_HEADERS)
            resp.raise_for_status()
            try:
                text = resp.content.decode("gbk")
            except UnicodeDecodeError:
                text = resp.text
    except Exception:
        logger.warning("sina index quote fetch failed for %s", codes, exc_info=True)
        return {}
    return parse_sina_index_quote(text)
