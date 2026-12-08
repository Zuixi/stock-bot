"""Eastmoney push2 HTTP client (batch-only endpoints, throttled)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

import httpx

from app.core.providers._http import UA, AsyncThrottle, safe_float, safe_int, singleton

logger = logging.getLogger(__name__)
_EM_UT = "fa5fd1943c7b386f172d6893dbfba10b"
_CLIST_BASE = _SNAPSHOT_BASE = "https://push2delay.eastmoney.com"
_HIS_BASE, _HIS_UT = "https://push2his.eastmoney.com", "b2884a393a59ad64002292a3e90d46a5"
_CLIST_PATH, _PAGE_SIZE, _MAX_PAGES = "/api/qt/clist/get", 100, 60
_BOARD_FS = {"industry": "m:90+t:2+f:!50", "concept": "m:90+t:3+f:!50", "region": "m:90+t:1+f:!50"}
_SM_FIELDS = "f12,f14,f3,f6,f62,f66,f72,f104,f105,f106,f128,f136,f140,f184"
_BL_FIELDS = "f12,f14,f3,f6,f62,f104,f105,f106,f128,f136,f140,f184"
_FLOW_SPEC = "pct_change:f3 amount:f6 main_net_inflow:f62 super_large_net:f66 large_net:f72 main_net_ratio:f184 lead_stock_pct:f136"  # noqa: E501
_MF_SPEC = "amount:f6 main_net:f62 super_large_net:f66 large_net:f72 mid_net:f78 small_net:f84 main_ratio:f184"  # noqa: E501
_FFLOW_KEYS = "trade_date main_net small_net mid_net large_net super_large_net main_ratio close pct_change amount".split()  # noqa: E501
_ZT_KEYS = (
    "symbol name streak days boards seal_time seal_fund break_count board_name amount".split()
)


def _num(v: Any) -> float | None:
    return None if v is None or isinstance(v, str) else float(v)


def _nums(d: dict[str, Any], spec: str) -> dict[str, float | None]:
    return {k: _num(d.get(f)) for k, f in (p.split(":") for p in spec.split())}


def _clist_p(
    fs: str, fields: str, pn: int = 1, pz: int = _PAGE_SIZE, fid: str = "f12", ut: bool = False
) -> dict[str, Any]:
    base = dict(pn=pn, pz=pz, po=1, np=1, fltt=2, invt=2, fid=fid, fs=fs, fields=fields)
    return {**base, "ut": _EM_UT} if ut else base


def _ulist_p(fields: str, secids: str) -> dict[str, Any]:
    return dict(ut=_EM_UT, fltt=2, invt=2, np=1, fields=fields, secids=secids)


def _map_sector_flow_row(d: dict[str, Any]) -> dict[str, Any]:
    return {
        "board_code": str(d.get("f12")),
        "board_name": d.get("f14"),
        **_nums(d, _FLOW_SPEC),
        "up_count": safe_int(d.get("f104")),
        "flat_count": safe_int(d.get("f106")),
        "down_count": safe_int(d.get("f105")),
        "lead_stock_name": d.get("f128"),
        "lead_stock_code": d.get("f140"),
    }


def _map_concept_board(d: dict[str, Any]) -> dict[str, Any]:
    cs = [_num(d.get(f)) for f in ("f104", "f105", "f106")]
    tot = None if all(c is None for c in cs) else sum(int(c) for c in cs if c is not None)
    return {"board_code": str(d.get("f12")), "board_name": d.get("f14"), "member_total": tot}


def _req_fs(val: str, name: str) -> str:
    if val not in _BOARD_FS:
        raise ValueError(f"{name} must be industry|concept|region, got {val}")
    return _BOARD_FS[val]


class EastmoneyClient:
    """Throttled read-only Eastmoney batch client."""

    ZT_POOL_PATH, ZT_POOL_BASE = "/getTopicZTPool", "https://push2ex.eastmoney.com"

    def __init__(self) -> None:
        self._throttle = AsyncThrottle(0.3)
        hdrs = {"User-Agent": UA, "Referer": "https://quote.eastmoney.com/"}
        self._client = httpx.AsyncClient(headers=hdrs, timeout=httpx.Timeout(10.0))

    async def _get_json(self, base: str, path: str, params: dict[str, Any]) -> dict[str, Any]:
        await self._throttle.wait()
        try:
            resp = await self._client.get(base + path, params=params)
        except httpx.TransportError:
            await asyncio.sleep(0.5)
            resp = await self._client.get(base + path, params=params)
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        if data.get("rc") not in (0, None):
            raise RuntimeError(f"eastmoney rc={data.get('rc')} path={path}")
        return data

    async def _get_diff(self, base: str, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        return list(
            ((await self._get_json(base, path, params)).get("data") or {}).get("diff") or []
        )

    async def _get_klines(self, path: str, params: dict[str, Any]) -> list[str]:
        return list(
            ((await self._get_json(_HIS_BASE, path, params)).get("data") or {}).get("klines") or []
        )

    async def fetch_index_snapshot(self, secids: list[str]) -> list[dict[str, Any]]:
        p = _ulist_p("f2,f3,f4,f12,f13,f14", ",".join(secids))
        return [
            {
                "code": d.get("f12"),
                "secid": f"{d.get('f13')}.{d.get('f12')}",
                "name": d.get("f14"),
                **_nums(d, "price:f2 pct_change:f3 change:f4"),
            }
            for d in await self._get_diff(_SNAPSHOT_BASE, "/api/qt/ulist.np/get", p)
        ]

    async def _paged_clist(
        self, fs: str, fields: str, mapper: Callable[[dict[str, Any]], dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], int | None]:
        rows: dict[str, dict[str, Any]] = {}
        total: float | None = None
        for pn in range(1, _MAX_PAGES + 1):
            p = _clist_p(fs, fields, pn=pn, ut=True)
            payload = (await self._get_json(_CLIST_BASE, _CLIST_PATH, p)).get("data") or {}
            if (pt := _num(payload.get("total"))) is not None:
                total = pt
            if not (diff := payload.get("diff") or []):
                break
            for d in diff:
                row = mapper(d)
                rows.setdefault(str(row.get("board_code") or row.get("symbol")), row)
            if total and len(rows) >= total:
                break
        else:
            logger.warning("clist paging hit _MAX_PAGES=%d, fs=%s", _MAX_PAGES, fs)
        if total is not None and len(rows) < total:
            logger.warning(
                "clist paging incomplete: fs=%s rows=%d total=%d", fs, len(rows), int(total)
            )
        return list(rows.values()), (None if total is None else int(total))

    async def fetch_concept_boards(self) -> list[dict[str, Any]]:
        fs = _BOARD_FS["concept"]
        return (await self._paged_clist(fs, "f12,f14,f104,f105,f106", _map_concept_board))[0]

    async def fetch_concept_members(self, board_code: str) -> list[dict[str, Any]]:
        return (
            await self._paged_clist(
                f"b:{board_code}",
                "f12,f13,f14",
                lambda d: {
                    "symbol": str(d.get("f12")),
                    "name": d.get("f14"),
                    "market_flag": d.get("f13"),
                },
            )
        )[0]

    async def fetch_sector_moneyflow(self, dimension: str) -> list[dict[str, Any]]:
        p = _clist_p(_req_fs(dimension, "dimension"), _SM_FIELDS, fid="f62")
        return [_map_sector_flow_row(d) for d in await self._get_diff(_CLIST_BASE, _CLIST_PATH, p)]

    async def fetch_sector_moneyflow_full(
        self, dimension: str
    ) -> tuple[list[dict[str, Any]], int | None]:
        return await self._paged_clist(
            _req_fs(dimension, "dimension"), _SM_FIELDS, _map_sector_flow_row
        )

    @staticmethod
    def _map_board_row(d: dict[str, Any]) -> dict[str, Any]:
        return {
            k: v
            for k, v in _map_sector_flow_row(d).items()
            if k not in ("super_large_net", "large_net")
        }

    async def fetch_board_list(
        self, category: Literal["industry", "concept", "region"]
    ) -> list[dict[str, Any]]:
        p = _clist_p(_req_fs(category, "category"), _BL_FIELDS, pz=100, fid="f3")
        return [self._map_board_row(d) for d in await self._get_diff(_CLIST_BASE, _CLIST_PATH, p)]

    async def fetch_board_stocks(self, board_code: str, limit: int = 50) -> list[dict[str, Any]]:
        p = _clist_p(f"b:{board_code}", "f12,f14,f3,f62", pz=limit, fid="f62")
        return [
            {
                "symbol": str(d.get("f12")),
                "name": d.get("f14"),
                **_nums(d, "pct_change:f3 main_net_inflow:f62"),
            }
            for d in await self._get_diff(_CLIST_BASE, _CLIST_PATH, p)
        ]

    async def fetch_market_moneyflow_today(self) -> dict[str, Any]:
        p = _ulist_p("f12,f14,f6,f62,f66,f72,f78,f84,f184", "1.000001,0.399001")
        mkts = [
            {"code": d.get("f12"), "name": d.get("f14"), **_nums(d, _MF_SPEC)}
            for d in await self._get_diff(_SNAPSHOT_BASE, "/api/qt/ulist.np/get", p)
            if _num(d.get("f62")) is not None
        ]
        sk = "amount main_net super_large_net large_net mid_net small_net".split()
        tot = {k: (round(sum(m[k] or 0.0 for m in mkts), 2) if mkts else None) for k in sk}
        return {"total": tot, "markets": mkts}

    async def fetch_market_moneyflow_daily(self, days: int) -> list[dict[str, Any]]:
        f2 = ",".join(f"f{i}" for i in range(51, 66))
        p = dict(
            lmt=days,
            klt=101,
            ut=_HIS_UT,
            fields1="f1,f2,f3,f7",
            fields2=f2,
            secid="1.000001",
            secid2="0.399001",
        )
        rows: list[dict[str, Any]] = []
        for line in await self._get_klines("/api/qt/stock/fflow/daykline/get", p):
            c = line.split(",")
            if len(c) < 14:
                continue
            mn, ln, sn = safe_float(c[1]), safe_float(c[4]), safe_float(c[5])
            if mn is not None and ln is not None and sn is not None and abs((ln + sn) - mn) > 1.0:
                logger.warning("fflow daykline identity broken, skip: %s", c[0])
                continue
            amt = safe_float(c[13])
            vs = [
                datetime.strptime(c[0], "%Y-%m-%d").date(),
                mn,
                safe_float(c[2]),
                safe_float(c[3]),
                ln,
                sn,
                safe_float(c[6]),
                safe_float(c[11]),
                safe_float(c[12]),
                amt * 1e8 if amt is not None else None,
            ]
            rows.append(dict(zip(_FFLOW_KEYS, vs, strict=True)))
        return rows

    @staticmethod
    def _map_zt_pool_row(d: dict[str, Any]) -> dict[str, Any]:
        fbt, zttj = d.get("fbt"), d.get("zttj") or {}
        s = None if fbt is None or fbt in ("", 0) else str(int(fbt)).zfill(6)
        st = f"{s[:2]}:{s[2:4]}:{s[4:6]}" if s else None
        vs = [
            str(d.get("c")),
            d.get("n"),
            _num(d.get("lbc")),
            zttj.get("days"),
            zttj.get("ct"),
            st,
            _num(d.get("fund")),
            _num(d.get("zbc")),
            d.get("hybk"),
            _num(d.get("amount")),
        ]
        return dict(zip(_ZT_KEYS, vs, strict=True))

    async def fetch_limit_up_pool(self, trade_date: str) -> list[dict[str, Any]]:
        p = dict(
            ut="7eea3edcaed734bea9cbfc24409ed989",
            dpt="wz.ztzt",
            Pageindex=0,
            pagesize=5000,
            sort="fbt:asc",
            date=trade_date,
        )
        data = await self._get_json(self.ZT_POOL_BASE, self.ZT_POOL_PATH, p)
        return [self._map_zt_pool_row(d) for d in (data.get("data") or {}).get("pool") or []]

    async def fetch_stock_daily_kline(self, secid: str, beg: str, end: str) -> list[dict[str, Any]]:
        f2 = ",".join(f"f{i}" for i in range(51, 62))
        p = dict(
            secid=secid,
            klt=101,
            fqt=0,
            beg=beg,
            end=end,
            ut=_HIS_UT,
            fields1="f1,f2,f3,f4,f5,f6",
            fields2=f2,
        )
        rows: list[dict[str, Any]] = []
        for line in await self._get_klines("/api/qt/stock/kline/get", p):
            c = line.split(",")
            if len(c) < 9:
                continue
            try:
                day = datetime.strptime(c[0], "%Y-%m-%d").date()
            except ValueError:
                continue
            if (close := safe_float(c[2])) is not None:
                rows.append({"trade_date": day, "close": close, "pct_chg": safe_float(c[8])})
        return rows


get_eastmoney_client = singleton(EastmoneyClient)
