"""CAAA 猪业分会（pig.caaa.cn）能繁母猪存栏月度客户端."""

from __future__ import annotations

import calendar
import html as html_mod
import logging
import re
from datetime import date

import httpx

from app.config import settings
from app.core.providers._http import UA, singleton

logger = logging.getLogger(__name__)
_BASE, _TIMEOUT, _INDEX_PAGES, _ARTICLE_KEYWORD = "https://pig.caaa.cn", 15.0, 3, "生猪产品数据"
_COLUMN_URL = f"{_BASE}/html/pig_rd/pig_hydt/"
_HEADERS = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"}
_SOW_RE = re.compile(r"能繁母猪存栏\s*(\d+(?:\.\d+)?)\s*万头")
_MOM_RE = re.compile(
    r"环比(下降|降低|回落|下跌|减少|上升|增长|升高|上涨|增加|降|升|涨|跌)?\s*(\d+(?:\.\d+)?)\s*%"
)
_NEG_VERBS = frozenset({"下降", "降低", "回落", "下跌", "减少", "降", "跌"})
_TITLE_MONTH_RE = re.compile(r"(20\d{2})\s*年\s*(\d{1,2})\s*月份")
_TEXT_MONTH_RE = re.compile(r"(20\d{2})\s*年\s*(\d{1,2})\s*月(?:末|底)")
_TEXT_QUARTER_RE = re.compile(r"(20\d{2})\s*年\s*([1-4])\s*季度(?:末|底)")
_PUBLISH_DATE_RE = re.compile(
    r"(?:原发表日期|发布日期|发布时间)[：:]\s*(20\d{2})-(\d{1,2})-(\d{1,2})"
)
_URL_DATE_RE = re.compile(r"/(20\d{2})/(\d{2})(\d{2})/\d+\.html")
_INDEX_ITEM_RE = re.compile(
    r'<a\s+href="([^"]*pig_hydt/\d+/\d+/\d+\.html)"[^>]*>.*?news_title_fz[^>]*>([^<]+)</div>', re.S
)


def _month_end(year: int, month: int) -> date | None:
    return (
        date(year, month, calendar.monthrange(year, month)[1])
        if 1 <= month <= 12 and 2000 <= year <= 2100
        else None
    )


def parse_sow_article(raw_html: str, url: str) -> dict | None:
    text = html_mod.unescape(re.sub(r"<[^>]+>", "", raw_html))
    sow = _SOW_RE.search(text)
    if sow is None or not 0 < (inv := float(sow.group(1))) < 100000:
        return None
    sentence = text[sow.end() :].split("。", 1)[0]
    mom_pct: float | None = None
    if (mom := _MOM_RE.search(sentence)) is not None:
        val = float(mom.group(2))
        mom_pct = -val if mom.group(1) in _NEG_VERBS else val
    ctx, url_m = text[max(0, sow.start() - 40) : sow.start()], _URL_DATE_RE.search(url)
    period: date | None = None
    for pat, target, mult in (
        (_TITLE_MONTH_RE, text, 1),
        (_TEXT_MONTH_RE, ctx, 1),
        (_TEXT_QUARTER_RE, ctx, 3),
    ):
        if period is None and (m := pat.search(target)) is not None:
            period = _month_end(int(m.group(1)), int(m.group(2)) * mult)
    if period is None and url_m is not None:
        period = _month_end(int(url_m.group(1)), int(url_m.group(2)))
    if period is None:
        return None
    dm = _PUBLISH_DATE_RE.search(text) or url_m
    adate = f"{int(dm.group(1)):04d}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}" if dm else ""
    return dict(
        period=period,
        inventory_wan_tou=inv,
        mom_pct=mom_pct,
        article_url=url,
        article_date=adate,
    )


def find_latest_data_article(index_html: str) -> str | None:
    for href, title in _INDEX_ITEM_RE.findall(index_html):
        if _ARTICLE_KEYWORD in title.strip():
            return href if href.startswith("http") else f"{_BASE}{href}"
    return None


class CaaaClient:
    """Async httpx client for pig.caaa.cn sow inventory articles."""

    async def _get_text(self, url: str) -> str:
        async with httpx.AsyncClient(
            headers=_HEADERS, timeout=_TIMEOUT, follow_redirects=True
        ) as c:
            resp = await c.get(url)
            resp.raise_for_status()
            return resp.text

    async def fetch_latest_sow_inventory(self) -> dict | None:
        try:
            if explicit := settings.caaa_sow_article_url.strip():
                return parse_sow_article(await self._get_text(explicit), explicit)
            for page in range(1, _INDEX_PAGES + 1):
                url = _COLUMN_URL if page == 1 else f"{_COLUMN_URL}{page}.html"
                if (link := find_latest_data_article(await self._get_text(url))) is not None:
                    if (res := parse_sow_article(await self._get_text(link), link)) is not None:
                        return res
                    logger.warning("CAAA article %s parsed no sow data (skipped)", link)
        except Exception as exc:
            logger.warning("CAAA sow inventory fetch failed (skipped): %s", exc)
        return None


get_caaa_client = singleton(CaaaClient)
