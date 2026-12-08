"""Service for managing user-defined SW industry tags on stocks."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.sw_industry import StockCustomSwTag, SwIndustryClass


async def get_custom_sw_tags(db: AsyncSession, symbol: str) -> list[dict[str, Any]]:
    t, c = StockCustomSwTag, SwIndustryClass
    rows = (
        await db.execute(
            select(t.industry_code, c.industry_name, c.level)
            .join(c, c.industry_code == t.industry_code)
            .where(t.symbol == symbol)
            .order_by(c.level, c.industry_code)
        )
    ).all()
    return [
        {"industryCode": r.industry_code, "industryName": r.industry_name, "level": r.level}
        for r in rows
    ]


async def set_custom_sw_tags(
    db: AsyncSession, symbol: str, industry_codes: list[str]
) -> list[dict[str, Any]]:
    if industry_codes:
        c = SwIndustryClass
        valid = set(
            (
                await db.execute(
                    select(c.industry_code).where(
                        c.industry_code.in_(industry_codes), c.level.in_([2, 3])
                    )
                )
            )
            .scalars()
            .all()
        )
        if invalid := [code for code in industry_codes if code not in valid]:
            raise ValueError(f"Invalid or non-L2/L3 industry codes: {invalid}")
    await db.execute(delete(StockCustomSwTag).where(StockCustomSwTag.symbol == symbol))
    for code in dict.fromkeys(industry_codes):
        db.add(StockCustomSwTag(symbol=symbol, industry_code=code))
    await db.flush()
    return await get_custom_sw_tags(db, symbol)


async def list_sw_options(db: AsyncSession, level: int) -> list[dict[str, Any]]:
    c = SwIndustryClass
    rows = (
        await db.execute(
            select(c.industry_code, c.industry_name, c.parent_code)
            .where(c.level == level)
            .order_by(c.industry_code)
        )
    ).all()
    return [
        {"code": r.industry_code, "name": r.industry_name, "parentCode": r.parent_code}
        for r in rows
    ]
