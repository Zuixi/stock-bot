"""macro_market_service 纯函数与容错降级单测（不触真实外部网络）。"""

from unittest.mock import AsyncMock

import pytest

from app.services import macro_market_service as mms


def test_commodity_specs_cover_core_and_extended():
    core = [s for s in mms.COMMODITY_SPECS if s["scope"] == "core"]
    ext = [s for s in mms.COMMODITY_SPECS if s["scope"] == "extended"]
    assert len(core) == 14
    assert len(ext) >= 19
    codes = {s["code"] for s in mms.COMMODITY_SPECS}
    assert {
        "LME_CA",
        "CU0",
        "XAU",
        "AU0",
        "WTI",
        "BRENT",
        "JM0",
        "J0",
        "LME_AL",
        "AL0",
        "LME_ZN",
        "ZN0",
        "RU0",
        "LC0",
    } <= codes
    assert {"LH0", "M0", "C0", "I0", "RB0", "BDI"} <= codes


def test_parse_sina_fx_line_valid_and_empty():
    cnh_line = (
        'var hq_str_fx_susdcnh="16:15:44,6.672700,6.673000,6.667600,120,'
        "6.667600,6.677000,6.665000,6.672700,离岸人民币（香港）,0.080000,"
        '0.005100,0.0018,,6.995700,6.642700,,2026-12-08";'
    )
    parsed = mms._parse_sina_fx_line(cnh_line)
    assert parsed["price"] == 6.6727
    assert parsed["change"] == 0.0051
    assert parsed["pct_change"] == 0.08
    assert parsed["trade_date"] == "2026-12-08"

    dxy_line = (
        'var hq_str_DINIW="16:15:45,104.6943,104.6943,104.6505,1776,'
        '104.6487,104.7727,104.5951,104.6943,美元指数,2026-12-08";'
    )
    dxy = mms._parse_sina_fx_line(dxy_line)
    assert dxy["price"] == 104.6943
    assert dxy["change"] == 0.0438
    assert dxy["trade_date"] == "2026-12-08"

    assert mms._parse_sina_fx_line('var hq_str_DINIW="";') == {}


@pytest.mark.asyncio
async def test_get_commodities_snapshot_degrades_gracefully(monkeypatch):
    monkeypatch.setattr(
        mms,
        "_fetch_domestic_futures",
        AsyncMock(
            return_value={
                "CU0": {
                    "price": 94220.0,
                    "change": 830.0,
                    "pct_change": 0.89,
                    "spark": [],
                    "trade_date": "2026-12-08",
                }
            }
        ),
    )
    monkeypatch.setattr(mms, "_fetch_foreign_hist_sync", lambda sym: {})
    monkeypatch.setattr(mms, "_fetch_bdi_sync", lambda: {})

    res = await mms.get_commodities_snapshot(cache=None)
    by_code = {i["code"]: i for i in res["items"]}
    assert by_code["CU0"]["price"] == 94220.0
    assert by_code["CU0"]["pct_change"] == 0.89
    # 缺失品种必须返回 None，绝不补 0
    assert by_code["WTI"]["price"] is None
    assert by_code["WTI"]["pct_change"] is None
    assert res["as_of"] == "2026-12-08"


@pytest.mark.asyncio
async def test_get_fx_rates_snapshot_returns_five_items(monkeypatch):
    monkeypatch.setattr(
        mms,
        "_fetch_sina_fx",
        AsyncMock(
            return_value={
                "fx_susdcnh": {
                    "price": 6.6727,
                    "change": 0.0051,
                    "pct_change": 0.08,
                    "trade_date": "2026-12-08",
                },
                "DINIW": {
                    "price": 104.69,
                    "change": 0.04,
                    "pct_change": 0.04,
                    "trade_date": "2026-12-08",
                },
            }
        ),
    )
    monkeypatch.setattr(
        mms,
        "_fetch_cfets_index",
        AsyncMock(
            return_value={
                "price": 105.68,
                "change": 0.38,
                "pct_change": 0.36,
                "spark": [105.3, 105.68],
                "trade_date": "2026-12-04",
            }
        ),
    )
    monkeypatch.setattr(
        mms,
        "_fetch_us10y_sync",
        lambda: {
            "price": 4.21,
            "change": -3.0,
            "pct_change": -0.71,
            "spark": [4.24, 4.21],
            "trade_date": "2026-12-07",
        },
    )

    res = await mms.get_fx_rates_snapshot(cache=None)
    assert [i["code"] for i in res["items"]] == ["USDCNH", "DXY", "USDCNY", "CFETS", "US10Y"]
    by_code = {i["code"]: i for i in res["items"]}
    assert by_code["USDCNH"]["price"] == 6.6727
    assert by_code["USDCNY"]["price"] is None
    assert by_code["US10Y"]["change"] == -3.0
    assert by_code["US10Y"]["change_unit"] == "bp"
