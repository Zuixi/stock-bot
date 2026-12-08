"""宏观市场快照服务：大宗商品（核心 + 投资者扩展）与外汇/美债收益率。

设计纪律：
- 缺数恒返回 ``None``（前端渲染 ``—``），**绝不**把缺失或上游失败折算成 0；
- 单路数据源失败或超时不拖垮整块面板，其余品种照常返回；
- 共享 Redis 短缓存（120s），全站用户共享一次上游拉取，避免刷爆外部接口；
- 全部数值均为真实市场数据源返回值，不做任何占位/估算数值。
"""

from __future__ import annotations

import asyncio
import logging
import math
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.core.redis import CacheClient

logger = logging.getLogger(__name__)

_SH = ZoneInfo("Asia/Shanghai")

COMMODITIES_CACHE_KEY = "market:macro:commodities:v2"
FX_RATES_CACHE_KEY = "market:macro:fx-rates:v1"
MACRO_CACHE_TTL = 120
_FETCH_TIMEOUT = 10.0

_SINA_FX_URL = "https://hq.sinajs.cn/"
_SINA_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Referer": "https://finance.sina.com.cn/",
}
_CFETS_URL = "https://www.chinamoney.com.cn/ags/ms/cm-u-bk-fx/RmbIdxHis"


def _safe_float(val: Any) -> float | None:
    """安全转为 finite float；NaN / Inf / 非法值一律返回 None。"""
    if val is None or val == "":
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _safe_str(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    return s or None


# ── 大宗商品品种登记表（6 大类 · 核心 12 + 扩展 14 = 26 品种）────────────────────
# source_kind:
#   - domestic_spot : akshare.futures_zh_spot（按 symbol 名称匹配，国内主力连续）
#   - foreign_hist  : akshare.futures_foreign_hist（国际期货日线 + 30日走势）
#   - bdi           : akshare.macro_shipping_bdi（波罗的海干散货指数）
COMMODITY_SPECS: list[dict[str, str]] = [
    # ── 1. 工业金属 ──────────────────────────────────────────────────────────
    {
        "code": "LME_CA",
        "name": "LME铜价",
        "category": "industrial_metals",
        "category_label": "工业金属",
        "venue": "LME · USD/吨",
        "unit": "USD/吨",
        "currency": "USD",
        "scope": "core",
        "source_kind": "foreign_hist",
        "upstream_symbol": "CAD",
    },
    {
        "code": "CU0",
        "name": "沪铜期货",
        "category": "industrial_metals",
        "category_label": "工业金属",
        "venue": "上期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "core",
        "source_kind": "domestic_spot",
        "upstream_symbol": "铜连续",
        "spot_code": "CU0",
    },
    {
        "code": "LME_AL",
        "name": "LME铝",
        "category": "industrial_metals",
        "category_label": "工业金属",
        "venue": "LME · USD/吨",
        "unit": "USD/吨",
        "currency": "USD",
        "scope": "core",
        "source_kind": "foreign_hist",
        "upstream_symbol": "AHD",
    },
    {
        "code": "AL0",
        "name": "沪铝期货",
        "category": "industrial_metals",
        "category_label": "工业金属",
        "venue": "上期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "core",
        "source_kind": "domestic_spot",
        "upstream_symbol": "铝连续",
        "spot_code": "AL0",
    },
    {
        "code": "LME_ZN",
        "name": "LME锌",
        "category": "industrial_metals",
        "category_label": "工业金属",
        "venue": "LME · USD/吨",
        "unit": "USD/吨",
        "currency": "USD",
        "scope": "core",
        "source_kind": "foreign_hist",
        "upstream_symbol": "ZSD",
    },
    {
        "code": "ZN0",
        "name": "沪锌期货",
        "category": "industrial_metals",
        "category_label": "工业金属",
        "venue": "上期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "core",
        "source_kind": "domestic_spot",
        "upstream_symbol": "沪锌连续",
        "spot_code": "ZN0",
    },
    {
        "code": "NI0",
        "name": "沪镍期货",
        "category": "industrial_metals",
        "category_label": "工业金属",
        "venue": "上期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "镍连续",
        "spot_code": "NI0",
    },
    {
        "code": "SN0",
        "name": "沪锡期货",
        "category": "industrial_metals",
        "category_label": "工业金属",
        "venue": "上期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "锡连续",
        "spot_code": "SN0",
    },
    # ── 2. 贵金属 ────────────────────────────────────────────────────────────
    {
        "code": "XAU",
        "name": "伦敦金现",
        "category": "precious_metals",
        "category_label": "贵金属",
        "venue": "国际现货 · USD/盎司",
        "unit": "USD/盎司",
        "currency": "USD",
        "scope": "core",
        "source_kind": "foreign_hist",
        "upstream_symbol": "XAU",
    },
    {
        "code": "AU0",
        "name": "沪金期货",
        "category": "precious_metals",
        "category_label": "贵金属",
        "venue": "上期所主力 · CNY/克",
        "unit": "CNY/克",
        "currency": "CNY",
        "scope": "core",
        "source_kind": "domestic_spot",
        "upstream_symbol": "黄金连续",
        "spot_code": "AU0",
    },
    {
        "code": "XAG",
        "name": "伦敦银现",
        "category": "precious_metals",
        "category_label": "贵金属",
        "venue": "国际现货 · USD/盎司",
        "unit": "USD/盎司",
        "currency": "USD",
        "scope": "extended",
        "source_kind": "foreign_hist",
        "upstream_symbol": "XAG",
    },
    {
        "code": "AG0",
        "name": "沪银期货",
        "category": "precious_metals",
        "category_label": "贵金属",
        "venue": "上期所主力 · CNY/千克",
        "unit": "CNY/千克",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "白银连续",
        "spot_code": "AG0",
    },
    # ── 3. 能源 ──────────────────────────────────────────────────────────────
    {
        "code": "WTI",
        "name": "WTI原油",
        "category": "energy",
        "category_label": "能源",
        "venue": "NYMEX · USD/桶",
        "unit": "USD/桶",
        "currency": "USD",
        "scope": "core",
        "source_kind": "foreign_hist",
        "upstream_symbol": "CL",
    },
    {
        "code": "BRENT",
        "name": "布伦特原油",
        "category": "energy",
        "category_label": "能源",
        "venue": "ICE · USD/桶",
        "unit": "USD/桶",
        "currency": "USD",
        "scope": "core",
        "source_kind": "foreign_hist",
        "upstream_symbol": "OIL",
    },
    {
        "code": "SC0",
        "name": "SC上海原油",
        "category": "energy",
        "category_label": "能源",
        "venue": "能源中心主力 · CNY/桶",
        "unit": "CNY/桶",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "上海原油连续",
        "spot_code": "SC0",
    },
    {
        "code": "NG",
        "name": "NYMEX天然气",
        "category": "energy",
        "category_label": "能源",
        "venue": "NYMEX · USD/百万英热",
        "unit": "USD/百万英热",
        "currency": "USD",
        "scope": "extended",
        "source_kind": "foreign_hist",
        "upstream_symbol": "NG",
    },
    # ── 4. 黑色系 ────────────────────────────────────────────────────────────
    {
        "code": "JM0",
        "name": "焦煤期货",
        "category": "ferrous",
        "category_label": "黑色系",
        "venue": "大商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "core",
        "source_kind": "domestic_spot",
        "upstream_symbol": "焦煤连续",
        "spot_code": "JM0",
    },
    {
        "code": "J0",
        "name": "焦炭期货",
        "category": "ferrous",
        "category_label": "黑色系",
        "venue": "大商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "core",
        "source_kind": "domestic_spot",
        "upstream_symbol": "焦炭连续",
        "spot_code": "J0",
    },
    {
        "code": "I0",
        "name": "铁矿石期货",
        "category": "ferrous",
        "category_label": "黑色系",
        "venue": "大商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "铁矿石连续",
        "spot_code": "I0",
    },
    {
        "code": "RB0",
        "name": "螺纹钢期货",
        "category": "ferrous",
        "category_label": "黑色系",
        "venue": "上期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "螺纹钢连续",
        "spot_code": "RB0",
    },
    {
        "code": "HC0",
        "name": "热卷期货",
        "category": "ferrous",
        "category_label": "黑色系",
        "venue": "上期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "热轧卷板连续",
        "spot_code": "HC0",
    },
    # ── 5. 化工与新能源材料 ──────────────────────────────────────────────────
    {
        "code": "RU0",
        "name": "天然橡胶期货",
        "category": "chemicals_new_energy",
        "category_label": "化工与新能源材料",
        "venue": "上期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "core",
        "source_kind": "domestic_spot",
        "upstream_symbol": "天然橡胶连续",
        "spot_code": "RU0",
    },
    {
        "code": "LC0",
        "name": "碳酸锂期货",
        "category": "chemicals_new_energy",
        "category_label": "化工与新能源材料",
        "venue": "广期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "core",
        "source_kind": "domestic_spot",
        "upstream_symbol": "碳酸锂连续",
        "spot_code": "LC0",
    },
    {
        "code": "SA0",
        "name": "纯碱期货",
        "category": "chemicals_new_energy",
        "category_label": "化工与新能源材料",
        "venue": "郑商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "纯碱连续",
        "spot_code": "SA0",
    },
    {
        "code": "SI0",
        "name": "工业硅期货",
        "category": "chemicals_new_energy",
        "category_label": "化工与新能源材料",
        "venue": "广期所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "工业硅连续",
        "spot_code": "SI0",
    },
    {
        "code": "TA0",
        "name": "PTA期货",
        "category": "chemicals_new_energy",
        "category_label": "化工与新能源材料",
        "venue": "郑商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "PTA连续",
        "spot_code": "TA0",
    },
    {
        "code": "V0",
        "name": "PVC期货",
        "category": "chemicals_new_energy",
        "category_label": "化工与新能源材料",
        "venue": "大商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "PVC连续",
        "spot_code": "V0",
    },
    # ── 6. 农产品、养殖链与航运 ──────────────────────────────────────────────
    {
        "code": "LH0",
        "name": "生猪期货",
        "category": "agri_shipping",
        "category_label": "农产品、养殖链与航运",
        "venue": "大商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "生猪连续",
        "spot_code": "LH0",
    },
    {
        "code": "M0",
        "name": "豆粕期货",
        "category": "agri_shipping",
        "category_label": "农产品、养殖链与航运",
        "venue": "大商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "豆粕连续",
        "spot_code": "M0",
    },
    {
        "code": "C0",
        "name": "玉米期货",
        "category": "agri_shipping",
        "category_label": "农产品、养殖链与航运",
        "venue": "大商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "玉米连续",
        "spot_code": "C0",
    },
    {
        "code": "P0",
        "name": "棕榈油期货",
        "category": "agri_shipping",
        "category_label": "农产品、养殖链与航运",
        "venue": "大商所主力 · CNY/吨",
        "unit": "CNY/吨",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "棕榈油连续",
        "spot_code": "P0",
    },
    {
        "code": "EC0",
        "name": "集运欧线期货",
        "category": "agri_shipping",
        "category_label": "农产品、养殖链与航运",
        "venue": "能源中心主力 · 点",
        "unit": "点",
        "currency": "CNY",
        "scope": "extended",
        "source_kind": "domestic_spot",
        "upstream_symbol": "集运指数欧线期货连续",
        "spot_code": "EC0",
    },
    {
        "code": "BDI",
        "name": "波罗的海干散货",
        "category": "agri_shipping",
        "category_label": "农产品、养殖链与航运",
        "venue": "BDI指数 · 点",
        "unit": "点",
        "currency": "USD",
        "scope": "extended",
        "source_kind": "bdi",
        "upstream_symbol": "BDI",
    },
]


def _parse_sina_domestic_future_line(raw: str) -> tuple[str, dict[str, Any]] | None:
    """解析新浪内盘期货行（`hq_str_nf_CU0="..."`）。"""
    if "hq_str_nf_" not in raw or '="' not in raw:
        return None
    code = raw.split("hq_str_nf_", 1)[1].split("=", 1)[0].strip()
    body = raw.split('="', 1)[1].rsplit('"', 1)[0]
    if not code or not body:
        return None
    parts = body.split(",")
    if len(parts) < 11:
        return None
    price = _safe_float(parts[8]) or _safe_float(parts[5])
    prev = _safe_float(parts[10]) or _safe_float(parts[5])
    change = round(price - prev, 4) if (price is not None and prev is not None) else None
    pct = round(change / prev * 100, 2) if (change is not None and prev) else None
    trade_date = _safe_str(parts[17]) if len(parts) > 17 else None
    if not trade_date or len(trade_date) != 10:
        trade_date = datetime.now(_SH).date().isoformat()
    return code, {
        "price": price,
        "change": change,
        "pct_change": pct,
        "spark": [],
        "trade_date": trade_date,
    }


async def _fetch_domestic_futures() -> dict[str, dict[str, Any]]:
    codes = [s["spot_code"] for s in COMMODITY_SPECS if s["source_kind"] == "domestic_spot"]
    url = f"{_SINA_FX_URL}?list={','.join(f'nf_{c}' for c in codes)}"
    out: dict[str, dict[str, Any]] = {}
    try:
        async with httpx.AsyncClient(timeout=_FETCH_TIMEOUT) as client:
            resp = await client.get(url, headers=_SINA_HEADERS)
            resp.raise_for_status()
            for line in resp.text.splitlines():
                parsed = _parse_sina_domestic_future_line(line)
                if parsed:
                    code, data = parsed
                    out[code] = data
    except Exception:
        logger.warning("domestic futures fetch failed", exc_info=True)
    return out


def _fetch_foreign_hist_sync(symbol: str) -> dict[str, Any]:
    import akshare as ak  # noqa: PLC0415

    df = ak.futures_foreign_hist(symbol=symbol)
    if df is None or df.empty:
        return {}
    tail = df.tail(31).to_dict("records")
    closes = [_safe_float(r.get("close")) for r in tail]
    valid_closes = [c for c in closes if c is not None]
    if not valid_closes:
        return {}
    last = valid_closes[-1]
    prev = valid_closes[-2] if len(valid_closes) >= 2 else None
    change = round(last - prev, 4) if prev is not None else None
    pct = round(change / prev * 100, 2) if (change is not None and prev) else None
    raw_date = tail[-1].get("date")
    trade_date = str(raw_date)[:10] if raw_date is not None else None
    return {
        "price": last,
        "change": change,
        "pct_change": pct,
        "spark": valid_closes[-30:],
        "trade_date": trade_date,
    }


def _fetch_bdi_sync() -> dict[str, Any]:
    import akshare as ak  # noqa: PLC0415

    df = ak.macro_shipping_bdi()
    if df is None or df.empty:
        return {}
    tail = df.tail(31).to_dict("records")
    vals = [_safe_float(r.get("最新值")) for r in tail]
    valid_vals = [v for v in vals if v is not None]
    if not valid_vals:
        return {}
    last = valid_vals[-1]
    prev = valid_vals[-2] if len(valid_vals) >= 2 else None
    change = round(last - prev, 2) if prev is not None else None
    pct = _safe_float(tail[-1].get("涨跌幅"))
    if pct is None and change is not None and prev:
        pct = round(change / prev * 100, 2)
    else:
        pct = round(pct, 2) if pct is not None else None
    raw_date = tail[-1].get("日期")
    trade_date = str(raw_date)[:10] if raw_date is not None else None
    return {
        "price": last,
        "change": change,
        "pct_change": pct,
        "spark": valid_vals[-30:],
        "trade_date": trade_date,
    }


async def _run_bounded(fn: Any, *args: Any, default: Any) -> Any:
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=_FETCH_TIMEOUT)
    except Exception:
        logger.warning(
            "macro fetch failed for %s(%s)", getattr(fn, "__name__", fn), args, exc_info=True
        )
        return default


async def get_commodities_snapshot(cache: CacheClient | None = None) -> dict[str, Any]:
    """大宗商品看板：6 大类 33 条合约/品种（核心 12 + 投资者扩展）。"""
    if cache is not None:
        cached = await cache.get(COMMODITIES_CACHE_KEY)
        if cached:
            cached_out: dict[str, Any] = cached
            return cached_out

    foreign_syms = [
        s["upstream_symbol"] for s in COMMODITY_SPECS if s["source_kind"] == "foreign_hist"
    ]
    domestic_task = _fetch_domestic_futures()
    bdi_task = _run_bounded(_fetch_bdi_sync, default={})
    foreign_tasks = [
        _run_bounded(_fetch_foreign_hist_sync, sym, default={}) for sym in foreign_syms
    ]

    results = await asyncio.gather(domestic_task, bdi_task, *foreign_tasks)
    domestic_map: dict[str, dict[str, Any]] = results[0]
    bdi_data: dict[str, Any] = results[1]
    foreign_map: dict[str, dict[str, Any]] = dict(zip(foreign_syms, results[2:]))

    items: list[dict[str, Any]] = []
    dates: list[str] = []
    for spec in COMMODITY_SPECS:
        kind = spec["source_kind"]
        sym = spec["upstream_symbol"]
        if kind == "domestic_spot":
            quote = domestic_map.get(spec["spot_code"], {})
        elif kind == "foreign_hist":
            quote = foreign_map.get(sym, {})
        else:
            quote = bdi_data

        td = quote.get("trade_date")
        if td:
            dates.append(td)
        items.append(
            {
                "code": spec["code"],
                "name": spec["name"],
                "category": spec["category"],
                "category_label": spec["category_label"],
                "venue": spec["venue"],
                "unit": spec["unit"],
                "currency": spec["currency"],
                "scope": spec["scope"],
                "price": quote.get("price"),
                "change": quote.get("change"),
                "pct_change": quote.get("pct_change"),
                "spark": quote.get("spark") or [],
                "trade_date": td,
            }
        )

    payload: dict[str, Any] = {
        "as_of": max(dates) if dates else None,
        "updated_at": datetime.now(_SH).isoformat(timespec="seconds"),
        "items": items,
    }
    if cache is not None and any(i["price"] is not None for i in items):
        await cache.set(COMMODITIES_CACHE_KEY, payload, ttl=MACRO_CACHE_TTL)
    return payload


def _parse_sina_fx_line(raw: str) -> dict[str, Any]:
    """解析新浪外汇/美元指数行（`fx_susdcnh` / `DINIW` / `fx_susdcny`）。"""
    if '="' not in raw:
        return {}
    body = raw.split('="', 1)[1].rsplit('"', 1)[0]
    if not body:
        return {}
    parts = body.split(",")
    if len(parts) < 10:
        return {}
    price = _safe_float(parts[8]) or _safe_float(parts[1])
    pre_close = _safe_float(parts[3])
    change = round(price - pre_close, 4) if (price is not None and pre_close is not None) else None
    pct = round(change / pre_close * 100, 2) if (change is not None and pre_close) else None
    trade_date = _safe_str(parts[-1])
    if trade_date and len(trade_date) != 10:
        trade_date = None
    return {
        "price": price,
        "change": change,
        "pct_change": pct,
        "trade_date": trade_date,
    }


async def _fetch_sina_fx() -> dict[str, dict[str, Any]]:
    codes = ["fx_susdcnh", "DINIW", "fx_susdcny"]
    url = f"{_SINA_FX_URL}?list={','.join(codes)}"
    out: dict[str, dict[str, Any]] = {}
    try:
        async with httpx.AsyncClient(timeout=_FETCH_TIMEOUT) as client:
            resp = await client.get(url, headers=_SINA_HEADERS)
            resp.raise_for_status()
            for line in resp.text.splitlines():
                for code in codes:
                    if f"hq_str_{code}=" in line:
                        parsed = _parse_sina_fx_line(line)
                        if parsed:
                            out[code] = parsed
    except Exception:
        logger.warning("sina fx fetch failed", exc_info=True)
    return out


async def _fetch_cfets_index() -> dict[str, Any]:
    end = datetime.now(_SH).date()
    start = end - timedelta(days=240)
    try:
        async with httpx.AsyncClient(timeout=_FETCH_TIMEOUT) as client:
            resp = await client.post(
                _CFETS_URL,
                data={
                    "startDate": start.isoformat(),
                    "endDate": end.isoformat(),
                    "pageNum": "1",
                    "pageSize": "40",
                },
            )
            resp.raise_for_status()
            records = resp.json().get("records") or []
    except Exception:
        logger.warning("CFETS RMB index fetch failed", exc_info=True)
        return {}

    ordered = sorted(
        (
            r
            for r in records
            if r.get("showDate") and _safe_float(r.get("cfetsIndexRate")) is not None
        ),
        key=lambda r: str(r["showDate"]),
    )
    if not ordered:
        return {}
    vals = [float(r["cfetsIndexRate"]) for r in ordered]
    last = vals[-1]
    prev = vals[-2] if len(vals) >= 2 else None
    change = round(last - prev, 2) if prev is not None else None
    pct = round(change / prev * 100, 2) if (change is not None and prev) else None
    return {
        "price": last,
        "change": change,
        "pct_change": pct,
        "spark": vals[-30:],
        "trade_date": str(ordered[-1]["showDate"])[:10],
    }


def _fetch_us10y_sync() -> dict[str, Any]:
    import akshare as ak  # noqa: PLC0415

    start = (datetime.now(_SH).date() - timedelta(days=90)).strftime("%Y%m%d")
    df = ak.bond_zh_us_rate(start_date=start)
    if df is None or df.empty or "美国国债收益率10年" not in df.columns:
        return {}
    rows: list[tuple[str, float]] = []
    for rec in df.to_dict("records"):
        v = _safe_float(rec.get("美国国债收益率10年"))
        d = rec.get("日期")
        if v is not None and d is not None:
            rows.append((str(d)[:10], v))
    if not rows:
        return {}
    vals = [v for _, v in rows]
    last = vals[-1]
    prev = vals[-2] if len(vals) >= 2 else None
    # 美债日变动按 BP 计（1 个百分点 = 100 bp）
    bp_change = round((last - prev) * 100, 1) if prev is not None else None
    pct = round((last - prev) / prev * 100, 2) if (prev is not None and prev) else None
    return {
        "price": last,
        "change": bp_change,
        "pct_change": pct,
        "spark": vals[-30:],
        "trade_date": rows[-1][0],
    }


async def get_fx_rates_snapshot(cache: CacheClient | None = None) -> dict[str, Any]:
    """外汇市场 + 美 10Y 国债收益率（5 大宏观锚）。"""
    if cache is not None:
        cached = await cache.get(FX_RATES_CACHE_KEY)
        if cached:
            cached_out: dict[str, Any] = cached
            return cached_out

    sina_data, cfets_data, us10y_data = await asyncio.gather(
        _fetch_sina_fx(),
        _fetch_cfets_index(),
        _run_bounded(_fetch_us10y_sync, default={}),
    )

    cnh = sina_data.get("fx_susdcnh", {})
    dxy = sina_data.get("DINIW", {})
    cny = sina_data.get("fx_susdcny", {})

    items: list[dict[str, Any]] = [
        {
            "code": "USDCNH",
            "name": "离岸美元兑人民币",
            "kind": "fx",
            "unit": "CNH",
            "price": cnh.get("price"),
            "change": cnh.get("change"),
            "pct_change": cnh.get("pct_change"),
            "change_unit": "%",
            "spark": [],
            "trade_date": cnh.get("trade_date"),
        },
        {
            "code": "DXY",
            "name": "美元指数",
            "kind": "index",
            "unit": "点",
            "price": dxy.get("price"),
            "change": dxy.get("change"),
            "pct_change": dxy.get("pct_change"),
            "change_unit": "%",
            "spark": [],
            "trade_date": dxy.get("trade_date"),
        },
        {
            "code": "USDCNY",
            "name": "在岸美元兑人民币",
            "kind": "fx",
            "unit": "CNY",
            "price": cny.get("price"),
            "change": cny.get("change"),
            "pct_change": cny.get("pct_change"),
            "change_unit": "%",
            "spark": [],
            "trade_date": cny.get("trade_date"),
        },
        {
            "code": "CFETS",
            "name": "CFETS人民币汇率指数",
            "kind": "index",
            "unit": "点",
            "price": cfets_data.get("price"),
            "change": cfets_data.get("change"),
            "pct_change": cfets_data.get("pct_change"),
            "change_unit": "%",
            "spark": cfets_data.get("spark") or [],
            "trade_date": cfets_data.get("trade_date"),
        },
        {
            "code": "US10Y",
            "name": "美10年期国债收益率",
            "kind": "yield",
            "unit": "%",
            "price": us10y_data.get("price"),
            "change": us10y_data.get("change"),
            "pct_change": us10y_data.get("pct_change"),
            "change_unit": "bp",
            "spark": us10y_data.get("spark") or [],
            "trade_date": us10y_data.get("trade_date"),
        },
    ]

    dates = [i["trade_date"] for i in items if i["trade_date"]]
    payload: dict[str, Any] = {
        "as_of": max(dates) if dates else None,
        "updated_at": datetime.now(_SH).isoformat(timespec="seconds"),
        "items": items,
    }
    if cache is not None and any(i["price"] is not None for i in items):
        await cache.set(FX_RATES_CACHE_KEY, payload, ttl=MACRO_CACHE_TTL)
    return payload
