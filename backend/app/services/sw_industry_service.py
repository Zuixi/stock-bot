"""申万行业分类与自定义标签 SQL/XLS 导入导出服务。"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.core.database import async_session_factory
from app.models.sw_industry import StockCustomSwTag, SwIndustryClass, SwIndustryMember
from app.services.sw_xls_parser import parse_sw_classes, parse_sw_members
from app.services.universe_ingest import Sess

logger = logging.getLogger(__name__)
_BACKEND_ROOT = Path(__file__).resolve().parents[2]
SW_SQL_FILE = _BACKEND_ROOT / "data" / "sw_seed.sql"
CUSTOM_TAGS_SQL_FILE = _BACKEND_ROOT / "data" / "sw_custom_tags_seed.sql"
_SW_DATA_DIR = (
    Path(settings.sw_data_dir)
    if settings.sw_data_dir
    else Path(__file__).resolve().parents[3] / "docs" / "references" / "sw" / "SwClass"
)
SW_CLASS_FILE = _SW_DATA_DIR / "SwClassCode_2021.xls"
SW_MEMBER_FILE = _SW_DATA_DIR / "最新个股行业分类.xlsx"


async def _with_db(db: Sess | None, fn: Callable[[Sess], Awaitable[int]]) -> int:
    if db is not None:
        return await fn(db)
    async with async_session_factory() as session:
        return await fn(session)


async def export_sw_to_sql(dest: Path | None = None) -> Path:
    dest = dest or SW_SQL_FILE
    async with async_session_factory() as db:
        qc = select(SwIndustryClass).order_by(SwIndustryClass.industry_code)
        qm = select(SwIndustryMember).order_by(
            SwIndustryMember.industry_code, SwIndustryMember.stock_code
        )
        classes = (await db.execute(qc)).scalars().all()
        members = (await db.execute(qm)).scalars().all()
    if not classes:
        raise RuntimeError("No SW classification data in DB to export")
    lines = [
        "-- Shenwan industry classification seed data",
        f"-- {len(classes)} classification nodes, {len(members)} member mappings",
        "-- Auto-generated — do not edit manually",
        "",
        "DELETE FROM sw_industry_members;",
        "DELETE FROM sw_industry_classes;",
        "",
    ]
    c_sql = (
        "INSERT INTO sw_industry_classes (industry_code, level, industry_name, parent_code) VALUES"
    )
    m_sql = "INSERT INTO sw_industry_members (industry_code, stock_code, symbol, stock_name) VALUES"
    c_rows = [
        f"  ('{c.industry_code}', {c.level}, '{c.industry_name.replace(chr(39), chr(39) * 2)}', "
        + (f"'{c.parent_code}'" if c.parent_code else "NULL")
        + ")"
        for c in classes
    ]
    m_rows = [
        f"  ('{m.industry_code}', '{m.stock_code}', '{m.symbol}', "
        f"'{(m.stock_name or '').replace(chr(39), chr(39) * 2)}')"
        for m in members
    ]
    for hdr, rows in ((c_sql, c_rows), (m_sql, m_rows)):
        for i in range(0, len(rows), 200):
            lines += [hdr, ",\n".join(rows[i : i + 200]) + ";", ""]
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"Exported SW seed SQL to {dest} ({dest.stat().st_size} bytes)")
    return dest


def _split_sql_statements(sql: str) -> list[str]:
    return [
        stmt
        for chunk in sql.split(";")
        if (
            stmt := "\n".join(
                ln for ln in chunk.splitlines() if not ln.strip().startswith("--")
            ).strip()
        )
    ]


async def _exec_sql_file(db: Sess, src: Path) -> bool:
    if not src.exists() or not (sql := src.read_text(encoding="utf-8")).strip():
        return False
    for stmt in _split_sql_statements(sql):
        await db.execute(text(stmt))
    await db.commit()
    return True


async def import_sw_from_sql(src: Path | None = None) -> dict[str, int]:
    async with async_session_factory() as db:
        if not await _exec_sql_file(db, src or SW_SQL_FILE):
            return {"classes": 0, "members": 0}
        c = len((await db.execute(select(SwIndustryClass.id))).scalars().all())
        m = len((await db.execute(select(SwIndustryMember.id))).scalars().all())
    res = {"classes": c, "members": m}
    logger.info(f"Imported SW data from SQL seed: {res}")
    return res


async def import_custom_tags_from_sql(src: Path | None = None) -> int:
    async with async_session_factory() as db:
        before = len((await db.execute(select(StockCustomSwTag.id))).scalars().all())
        if not await _exec_sql_file(db, src or CUSTOM_TAGS_SQL_FILE):
            return 0
        after = len((await db.execute(select(StockCustomSwTag.id))).scalars().all())
    logger.info(f"custom-tag overlay applied: {after} rows ({after - before:+d} this run)")
    return after


async def import_sw_classification(db: Sess | None = None) -> int:
    if not SW_CLASS_FILE.exists() or not (rows := parse_sw_classes(SW_CLASS_FILE)):
        return 0

    async def _do(session: Sess) -> int:
        for r in rows:
            upd = {
                "level": r["level"],
                "industry_name": r["industry_name"],
                "parent_code": r["parent_code"],
            }
            stmt = pg_insert(SwIndustryClass).values(**r)
            await session.execute(
                stmt.on_conflict_do_update(constraint="uq_sw_class_code", set_=upd)
            )
        await session.commit()
        return len(rows)

    count = await _with_db(db, _do)
    logger.info(f"Imported {count} SW industry classification nodes")
    return count


async def import_sw_members(db: Sess | None = None) -> int:
    if not SW_MEMBER_FILE.exists() or not (rows := parse_sw_members(SW_MEMBER_FILE)):
        return 0

    async def _do(session: Sess) -> int:
        await session.execute(delete(SwIndustryMember))
        for i in range(0, len(rows), 500):
            await session.execute(pg_insert(SwIndustryMember).values(rows[i : i + 500]))
        await session.commit()
        return len(rows)

    count = await _with_db(db, _do)
    logger.info(f"Imported {count} SW industry member mappings")
    return count


async def import_all() -> dict[str, int]:
    if SW_SQL_FILE.exists():
        result = await import_sw_from_sql()
    else:
        result = {"classes": await import_sw_classification(), "members": await import_sw_members()}
        if result["classes"] > 0:
            try:
                await export_sw_to_sql()
            except Exception:
                logger.warning("Failed to auto-export SW seed SQL", exc_info=True)
    try:
        await import_custom_tags_from_sql()
    except Exception:
        logger.warning("Failed to import custom-tag overlay seed", exc_info=True)
    return result


async def is_sw_data_loaded() -> bool:
    async with async_session_factory() as db:
        row = (await db.execute(select(SwIndustryClass.id).limit(1))).scalar_one_or_none()
        return row is not None
