"""SQLAlchemy ORM models (auto-imported to register all tables on Base.metadata)."""

from __future__ import annotations

import importlib

from app.core.database import Base

_MODULES = (
    "cluster company_dossier concept content daily_basic data_quality feature financial "
    "index_daily industry_research journal limit_down market_data quote research_backtest "
    "risk securities sse_index_snapshot stock strategy sw_industry task watchlist"
).split()
__all__: list[str] = []
for _m in _MODULES:
    _mod = importlib.import_module(f"app.models.{_m}")
    for _k, _v in vars(_mod).items():
        if (
            isinstance(_v, type)
            and issubclass(_v, Base)
            and _v is not Base
            and not _k.startswith("_")
        ):
            globals()[_k] = _v
            __all__.append(_k)
