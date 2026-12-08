"""Northbound moneyflow_hsgt.north_money caliber discriminator (net_buy vs turnover)."""

from __future__ import annotations

from datetime import date

# Semantic cutover: trade_date >= 2024-08-19 reports turnover instead of net_buy.
NORTHBOUND_TURNOVER_SINCE: date = date(2024, 8, 19)
NET_BUY: str = "net_buy"
TURNOVER: str = "turnover"
NORTHBOUND_AMOUNT_KINDS: tuple[str, str] = (NET_BUY, TURNOVER)


def northbound_amount_kind(trade_date: date) -> str:
    """Return 'net_buy' before NORTHBOUND_TURNOVER_SINCE, else 'turnover'."""
    return TURNOVER if trade_date >= NORTHBOUND_TURNOVER_SINCE else NET_BUY
