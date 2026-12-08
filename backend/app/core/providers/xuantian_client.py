"""Xuantian (xt.yangzhu.vip) hog capacity client."""

from __future__ import annotations

import calendar
import logging
import re
from datetime import date

import httpx

from app.core.providers._http import UA, singleton

logger = logging.getLogger(__name__)
_BASE, _TIMEOUT = "https://xt.yangzhu.vip/data/getmapdata", 15.0
_HEADERS = {
    "Referer": "https://zhujia.zhuwang.com.cn/",
    "Origin": "https://zhujia.zhuwang.com.cn",
    "User-Agent": UA,
}
CAPACITY_COLUMNS = ("sow_inventory", "pork_output", "hog_inventory", "hog_slaughter_quarterly")
_YEAR_RE = re.compile(r"^(\d{4})$")
_QUARTER_RE = re.compile(r"^(\d{4})年([一二三四1-4])季度")
_MONTH_RE = re.compile(r"^(\d{4})年(\d{1,2})月")
_QUARTER_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}


def _parse_period(raw: str) -> tuple[date, str]:
    s = raw.strip()
    if m := _YEAR_RE.match(s):
        return date(int(m.group(1)), 12, 31), "yearly"
    if m := _QUARTER_RE.match(s):
        qn = {"一": 1, "二": 2, "三": 3, "四": 4}.get(m.group(2), m.group(2))
        mo, d = _QUARTER_END[int(qn)]
        return date(int(m.group(1)), mo, d), "quarterly"
    if m := _MONTH_RE.match(s):
        y, mo = int(m.group(1)), int(m.group(2))
        return date(y, mo, calendar.monthrange(y, mo)[1]), "monthly"
    raise ValueError(f"unparseable period: {raw!r}")


def parse_capacity_rows(data: list) -> list[dict]:
    out: list[dict] = []
    for row in data:
        try:
            period, freq = _parse_period(str(row[0]))
        except ValueError:
            logger.warning("xuantian unparseable period %r (row skipped)", row[0])
            continue
        if vals := {k: v for i, k in enumerate(CAPACITY_COLUMNS, 1) if (v := float(row[i])) > 0}:
            out.append({"period": period, "freq": freq, "values": vals, "raw_period": str(row[0])})
    return out


class XuantianClient:
    """Async httpx client for xt.yangzhu.vip capacity series."""

    async def fetch_capacity(self) -> list[dict] | None:
        try:
            async with httpx.AsyncClient(headers=_HEADERS, timeout=_TIMEOUT) as c:
                resp = await c.post(_BASE, params={"ptype": "7", "areano": "-1"})
                resp.raise_for_status()
                payload = resp.json()
            if payload.get("code") != 200:
                logger.warning("xuantian non-200 code %s (skipped)", payload.get("code"))
                return None
            return parse_capacity_rows(payload["data"])
        except Exception as exc:
            logger.warning("xuantian capacity fetch failed (skipped): %s", exc)
            return None


get_xuantian_client = singleton(XuantianClient)
