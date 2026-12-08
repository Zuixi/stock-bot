"""CNINFO (巨潮资讯) public announcement search client (hisAnnouncement/query)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal, cast
from zoneinfo import ZoneInfo

import httpx

from app.core.providers._http import UA, singleton

_QUERY_URL, _PDF_BASE = (
    "http://www.cninfo.com.cn/new/hisAnnouncement/query",
    "http://static.cninfo.com.cn/",
)
_TAG_RE = re.compile(r"<[^>]+>")
AnnouncementCategory = Literal["report", "event", "equity_change"]
ANNOUNCEMENT_CATEGORIES: tuple[AnnouncementCategory, ...] = ("report", "event", "equity_change")
ANNOUNCEMENT_CATEGORY_QUERY: dict[str, str] = {
    "report": (
        "category_yjdbg_szsh;category_bndbg_szsh;category_sjdbg_szsh;"
        "category_ndbg_szsh;category_yjygjxz_szsh;category_yjkb_szsh"
    ),
    "event": "category_zf_szsh;category_pgjz_szsh;category_gqfpxzcs_szsh;category_lr_gqbl_szsh",
    "equity_change": "category_gqbd_szsh",
}
ANNOUNCEMENT_FETCH_LIMITS: dict[str, tuple[int, int]] = {
    "report": (30, 10),
    "event": (30, 10),
    "equity_change": (50, 25),
}


def _assert_announcement_categories() -> None:
    cats, codes = set(ANNOUNCEMENT_CATEGORIES), list(ANNOUNCEMENT_CATEGORY_QUERY.values())
    ok = (
        set(ANNOUNCEMENT_CATEGORY_QUERY) == cats == set(ANNOUNCEMENT_FETCH_LIMITS)
        and len(set(codes)) == len(codes)
        and all(c.startswith("category_") for c in codes)
    )
    if not ok:
        raise RuntimeError("ANNOUNCEMENT category config invalid")


_assert_announcement_categories()


def _map_announcement_record(a: dict[str, Any], category: str) -> dict[str, Any]:
    ts = datetime.fromtimestamp(int(a["announcementTime"]) / 1000, tz=ZoneInfo("Asia/Shanghai"))
    return {
        "announcement_id": str(a["announcementId"]),
        "sec_code": a.get("secCode") or "",
        "sec_name": a.get("secName"),
        "title": _TAG_RE.sub("", a.get("announcementTitle") or ""),
        "announce_time": ts.replace(tzinfo=None),
        "category": category,
        "pdf_url": _PDF_BASE + a["adjunctUrl"] if a.get("adjunctUrl") else None,
    }


class CninfoClient:
    """Async client for public cninfo announcement search (hisAnnouncement/query)."""

    def __init__(self) -> None:
        hdrs = {"User-Agent": UA, "Referer": "http://www.cninfo.com.cn/"}
        self._client = httpx.AsyncClient(headers=hdrs, timeout=httpx.Timeout(15.0))

    async def _post_json(self, url: str, data: dict[str, Any]) -> dict[str, Any]:
        resp = await self._client.post(url, data=data)
        resp.raise_for_status()
        return cast("dict[str, Any]", resp.json())

    async def _fetch_announcement_page(
        self, se_date: str, category_key: AnnouncementCategory, page: int, page_size: int
    ) -> list[dict[str, Any]]:
        payload = dict(
            pageNum=page,
            pageSize=page_size,
            column="szse",
            tabName="fulltext",
            seDate=se_date,
            category=ANNOUNCEMENT_CATEGORY_QUERY[category_key],
            isHLtitle="true",
        )
        return list((await self._post_json(_QUERY_URL, payload)).get("announcements") or [])

    async def fetch_announcements(
        self,
        se_date: str,
        category_key: AnnouncementCategory,
        page_size: int | None = None,
        max_pages: int | None = None,
    ) -> list[dict[str, Any]]:
        dsz, dmp = ANNOUNCEMENT_FETCH_LIMITS[category_key]
        sz, mp = page_size or dsz, max_pages or dmp
        rows: list[dict[str, Any]] = []
        for page in range(1, mp + 1):
            anns = await self._fetch_announcement_page(se_date, category_key, page, sz)
            rows.extend(_map_announcement_record(a, category_key) for a in anns)
            if len(anns) < sz:
                return rows
        if await self._fetch_announcement_page(se_date, category_key, mp + 1, sz):
            raise RuntimeError(
                f"公告类目 {category_key} 在窗口 {se_date} 超出分页上限（{sz}×{mp}）；"
                f"请调大 ANNOUNCEMENT_FETCH_LIMITS[{category_key!r}]"
            )
        return rows


get_announcement_client = singleton(CninfoClient)
