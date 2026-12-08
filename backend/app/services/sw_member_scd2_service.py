"""S1.4 申万成分归属 SCD2 采集与运行记录服务（上游 TuShare index_member）。"""

from __future__ import annotations

import csv
import logging
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.providers import tushare_client as tc
from app.models.stock import Stock
from app.models.sw_industry import SwIndustryClass, SwIndustryMemberPeriod, SwMemberIngestRun
from app.services.market_data_service import _today_sh
from app.services.universe_ingest import AnyDict, OptDate, Sess, parse_listing_date, pick_attrs

logger = logging.getLogger(__name__)
_MEMBER_COLUMNS = ("index_code", "con_code", "in_date", "out_date", "is_new")
_SW_MAPPING_FILE = Path(__file__).resolve().parents[2] / "data" / "sw_index_mapping.csv"
DEFAULT_LEVELS: tuple[int, ...] = (1, 2, 3)
_LEVEL_DROP_TOLERANCE, _MAX_ZERO_ROW_RATIO = 0.20, 0.30
_LEVEL_PART_RE = re.compile(r"^L(\d+):指数\s+\d+/\d+,行\s+(\d+)$")


@dataclass(frozen=True)
class SwIndexRef:
    industry_code: str
    index_code: str
    level: int
    industry_name: str


@dataclass
class SwMemberIngestResult:
    as_of: date
    levels: tuple[int, ...]
    requested_indices: int
    index_codes: int
    rows_inserted: int
    rows_updated: int
    zero_row_indices: list[str]
    coverage_per_level: dict[int, tuple[int, int]]
    fully_ingested: bool
    status: str
    failed: dict[str, str] = field(default_factory=dict)

    @property
    def rows_upserted(self) -> int:
        return self.rows_inserted + self.rows_updated


def parse_sw_index_mapping(path: Path | None = None) -> list[SwIndexRef]:
    with (path or _SW_MAPPING_FILE).open(encoding="utf-8", newline="") as fh:
        lines = [ln for ln in fh if not ln.startswith("#")]
    out: list[SwIndexRef] = []
    for r in csv.DictReader(lines):
        ic, idx, lv = ((r.get(k) or "").strip() for k in ("industry_code", "index_code", "level"))
        if ic and idx and lv.isdigit():
            out.append(SwIndexRef(ic, idx, int(lv), (r.get("industry_name") or "").strip()))
    return out


def normalize_member_rows(df: pd.DataFrame, ref: SwIndexRef) -> list[dict[str, object]]:
    if df.empty:
        return []
    if missing := [c for c in _MEMBER_COLUMNS if c not in df.columns]:
        raise ValueError(f"index_member 返回缺列 {missing}（实测列 {list(df.columns)}）")
    out: list[dict[str, object]] = []
    for rec in df.to_dict("records"):
        if (ef := parse_listing_date(rec.get("in_date"))) is None:
            continue
        code = str(rec["con_code"])
        cur = str(rec.get("is_new", "")).strip().upper() == "Y"
        et = parse_listing_date(rec.get("out_date"))
        row: dict[str, object] = {
            "industry_code": ref.industry_code,
            "stock_code": code,
            "symbol": code.split(".")[0],
        }
        out.append(
            {
                **row,
                "effective_from": ef,
                "effective_to": et,
                "is_current": cur,
                "source": "tushare:index_member",
            }
        )
    return out


async def upsert_period_rows(db: Sess, rows: list[dict[str, object]]) -> tuple[int, int]:
    if not rows:
        return 0, 0
    ins = pg_insert(SwIndustryMemberPeriod).values(rows)
    upd = {
        "is_current": ins.excluded.is_current,
        "source": ins.excluded.source,
        "updated_at": func.now(),
    }
    c_to = text("COALESCE(effective_to, DATE '9999-12-31')")
    idx_cols: list[object] = ["industry_code", "stock_code", "effective_from", c_to]
    stmt = ins.on_conflict_do_update(index_elements=idx_cols, set_=upd)  # type: ignore[arg-type]
    res = await db.execute(stmt.returning(text("(xmax = 0) AS inserted")))
    flags = [bool(r[0]) for r in res.all()]
    ins_n = sum(flags)
    return ins_n, len(flags) - ins_n


async def _stock_names(db: Sess) -> dict[str, str]:
    rows = (await db.execute(select(Stock.symbol, Stock.name))).all()
    return {str(sym): str(nm) for sym, nm in rows if nm}


async def _previous_level_totals(db: Sess) -> dict[int, int]:
    r = SwMemberIngestRun
    q = (
        select(r.detail)
        .where(r.fully_ingested.is_(True), r.status == "ok")
        .order_by(r.id.desc())
        .limit(1)
    )
    if not (row := (await db.execute(q)).scalar_one_or_none()):
        return {}
    return {
        int(m.group(1)): int(m.group(2))
        for p in str(row).split("|")
        if (m := _LEVEL_PART_RE.match(p.strip()))
    }


def _check_level_floors(
    coverage: dict[int, tuple[int, int]], previous: dict[int, int]
) -> list[str]:
    reasons: list[str] = []
    for lv, (indices, rows) in sorted(coverage.items()):
        if indices <= 0:
            reasons.append(f"L{lv} 成功指数为 0")
        if rows <= 0:
            reasons.append(f"L{lv} 区间行总数为 0")
        if (prev := previous.get(lv)) and prev > 0 and rows < prev * (1 - _LEVEL_DROP_TOLERANCE):
            drop = (prev - rows) / prev * 100
            reasons.append(f"L{lv} 行数 {rows} 较上次 {prev} 跌 {drop:.0f}%（阈值 20%）")
    return reasons


async def ingest_sw_member_periods(
    db: Sess,
    *,
    levels: tuple[int, ...] = DEFAULT_LEVELS,
    limit: int | None = None,
    refs: list[SwIndexRef] | None = None,
) -> SwMemberIngestResult:
    all_refs = refs if refs is not None else parse_sw_index_mapping()
    wanted = [r for r in all_refs if r.level in levels]
    truncated = limit is not None and limit < len(wanted)
    if truncated:
        wanted = wanted[:limit]
    client, names = tc.get_tushare_client(), await _stock_names(db)
    known = {
        str(c) for c in (await db.execute(select(SwIndustryClass.industry_code))).scalars().all()
    }
    prev_totals = await _previous_level_totals(db)
    as_of, failed, zero_row = _today_sh(), {}, []
    per_lv: dict[int, int] = {}
    per_lv_idx: dict[int, int] = {}
    inserted = updated = 0
    for ref in wanted:
        if known and ref.industry_code not in known:
            failed[ref.index_code] = f"industry_code {ref.industry_code} 不在 sw_industry_classes"
            continue
        try:
            df = await client.fetch_index_member(index_code=ref.index_code)
        except Exception as exc:  # noqa: BLE001
            failed[ref.index_code] = f"{type(exc).__name__}: {exc}"
            logger.warning(f"index_member fetch failed for {ref.index_code}: {exc}")
            continue
        per_lv_idx[ref.level] = per_lv_idx.get(ref.level, 0) + 1
        if df.empty:
            zero_row.append(ref.index_code)
            continue
        rows = normalize_member_rows(df, ref)
        for row in rows:
            row["stock_name"] = names.get(str(row["symbol"]))
        ins, upd = await upsert_period_rows(db, rows)
        inserted, updated = inserted + ins, updated + upd
        per_lv[ref.level] = per_lv.get(ref.level, 0) + len(rows)
    cov = {lv: (per_lv_idx.get(lv, 0), per_lv.get(lv, 0)) for lv in levels}
    floor = _check_level_floors(cov, prev_totals)
    zr = len(zero_row) / len(wanted) if wanted else 0.0
    if zr > _MAX_ZERO_ROW_RATIO:
        thr = f"{_MAX_ZERO_ROW_RATIO:.0%}"
        floor.append(f"上游 0 行响应 {len(zero_row)}/{len(wanted)}（{zr:.0%}）超过阈值 {thr}")
    fully = (not truncated) and (not failed) and not floor
    status = "ok" if fully else "partial"
    parts = [
        f"L{lv}:指数 {i}/{sum(r.level == lv for r in all_refs)},行 {c}"
        for lv, (i, c) in sorted(cov.items())
    ]
    parts += [f"0行指数 {len(zero_row)}", f"新增 {inserted}/更新 {updated}"]
    if truncated:
        parts.append(f"limit 截断（{len(wanted)}/{sum(r.level in levels for r in all_refs)}）")
    if floor:
        parts.append("下界未过：" + "；".join(floor))
    if failed:
        sample = "; ".join(f"{k}: {v}" for k, v in list(failed.items())[:3])
        parts.append(f"{len(failed)} 个指数失败：{sample}")
    ok = len(wanted) - len(failed)
    run: AnyDict = {
        "as_of": as_of,
        "index_codes": ok,
        "rows_upserted": inserted + updated,
        "rows_inserted": inserted,
    }
    run.update(rows_updated=updated, fully_ingested=fully, zero_row_indices=len(zero_row))
    db.add(SwMemberIngestRun(**run, status=status, detail=" | ".join(parts)[:512]))
    await db.commit()
    return SwMemberIngestResult(
        as_of, levels, len(wanted), ok, inserted, updated, zero_row, cov, fully, status, failed
    )


async def get_member_as_of(db: Sess) -> OptDate:
    r = SwMemberIngestRun
    q = select(func.max(r.as_of)).where(r.fully_ingested.is_(True), r.status == "ok")
    return (await db.execute(q)).scalar_one_or_none()


async def get_last_run(db: Sess) -> dict[str, object] | None:
    q = select(SwMemberIngestRun).order_by(SwMemberIngestRun.id.desc()).limit(1)
    if (r := (await db.execute(q)).scalar_one_or_none()) is None:
        return None
    ints = {
        k: int(getattr(r, k))
        for k in ("index_codes", "rows_inserted", "rows_updated", "zero_row_indices")
    }
    return {
        **pick_attrs(r, "as_of status detail"),
        "fully_ingested": bool(r.fully_ingested),
        **ints,
    }
