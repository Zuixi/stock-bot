"""Shared helpers for `backend/scripts/` CLI and artifact-builder scripts."""

from __future__ import annotations

import argparse
import asyncio
import calendar
import json
import os
import sys
import unicodedata
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
_TOKEN_FALLBACKS = (REPO_ROOT / ".env", BACKEND_ROOT / ".env")


def ensure_tushare_token(*, require: bool = False) -> str:
    if token := (os.environ.get("TUSHARE_TOKEN") or ""):
        return token
    from dotenv import dotenv_values

    for path in _TOKEN_FALLBACKS:
        if path.exists() and (token := (dotenv_values(path).get("TUSHARE_TOKEN") or "")):
            os.environ["TUSHARE_TOKEN"] = token
            print(f"[ENV ] TUSHARE_TOKEN loaded from {path} (value not printed)")
            return token
    if require:
        raise SystemExit("[FATAL] no TUSHARE_TOKEN found")
    return ""


def parse_day(raw: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:  # pragma: no cover
        raise argparse.ArgumentTypeError(f"日期须为 YYYY-MM-DD：{raw!r}") from exc


def chunk_windows(start: date, end: date, chunk_days: int) -> list[tuple[date, date]]:
    out, cur = [], start
    while cur <= end:
        win_end = min(cur + timedelta(days=chunk_days - 1), end)
        out.append((cur, win_end))
        cur = win_end + timedelta(days=1)
    return out


def shift_months(day: date, months: int) -> date:
    y, m0 = divmod(day.year * 12 + (day.month - 1) + months, 12)
    return date(y, m0 + 1, min(day.day, calendar.monthrange(y, m0 + 1)[1]))


def pad_cjk(value: str, width: int) -> str:
    shown = sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in value)
    return value + " " * max(0, width - shown)


def med_sql(col: str, p: float = 0.5) -> str:
    return f"percentile_cont({p}) WITHIN GROUP (ORDER BY {col})"


def fwd_return_ctes(horizons: tuple[int, ...], *, extra_cols: str = "", scale: float = 1.0) -> str:
    mul = f" * {scale}" if scale != 1.0 else ""
    cc = ", ".join(f"b{h}.c AS c{h}" for h in horizons)
    fj = " ".join(f"LEFT JOIN cal_idx f{h} ON f{h}.idx = c0.idx + {h}" for h in horizons)
    bj = " ".join(
        f"LEFT JOIN cum b{h} ON b{h}.stock_id=a.stock_id AND b{h}.trade_date=f{h}.trade_date"
        for h in horizons
    )
    rc = ", ".join(
        f"CASE WHEN c{h} IS NOT NULL THEN least(greatest(exp(c{h}-c)-1,-0.5),0.5){mul} END AS r{h}"
        for h in horizons
    )
    return (
        "cal_idx AS (SELECT trade_date, row_number() OVER (ORDER BY trade_date) AS idx "
        "FROM (SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date <= :as_of) c),\n"
        f"base AS (SELECT stock_id, trade_date, close, pre_close{extra_cols} FROM daily_quotes "
        "WHERE trade_date>=:lookback_start AND trade_date<=:as_of AND close>0 AND pre_close>0),\n"
        "cum AS (SELECT stock_id, trade_date, sum(ln(close / pre_close)) "
        "OVER (PARTITION BY stock_id ORDER BY trade_date) AS c FROM base),\n"
        f"fwd AS (SELECT a.stock_id, a.trade_date, a.c, {cc} FROM cum a "
        f"JOIN cal_idx c0 USING (trade_date) {fj} {bj} WHERE a.trade_date >= :window_start),\n"
        f"ret AS (SELECT stock_id, trade_date, {rc} FROM fwd),\n"
        "sector_l1 AS (SELECT m.symbol, c1.industry_code AS l1_code FROM sw_industry_members m "
        "JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3 "
        "JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code "
        "JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code)"
    )


def run_cli(fn: Callable[[], Awaitable[int]]) -> int:
    try:
        return asyncio.run(fn())
    except KeyboardInterrupt:  # pragma: no cover
        return 130


async def latest_quote_day(db: AsyncSession) -> date | None:
    from sqlalchemy import text

    return cast(
        "date | None", (await db.execute(text("SELECT max(trade_date) FROM daily_quotes"))).scalar()
    )


async def run_readonly_build(fn: Callable[[AsyncSession], Awaitable[Any]]) -> dict[str, Any]:
    from sqlalchemy import text

    from app.core.database import async_session_factory, engine

    try:
        async with async_session_factory() as s:
            await s.execute(text("SET TRANSACTION READ ONLY"))
            return cast("dict[str, Any]", await fn(s))
    finally:
        await engine.dispose()


async def run_chunked_windows(
    windows: Sequence[tuple[date, date]], step_fn: Any, *, keys: Iterable[str], sleep: float
) -> dict[str, int]:
    from app.core.database import async_session_factory

    totals = {k: 0 for k in keys}
    for idx, (s, e) in enumerate(windows, 1):
        async with async_session_factory() as db:
            res = await step_fn(db, s, e)
            await db.commit()
        for k in totals:
            totals[k] += int(res.get(k, 0))
        print(f"  [{idx}/{len(windows)}] {s}~{e} → {res}")
        if idx < len(windows) and sleep > 0:
            await asyncio.sleep(sleep)
    return totals


def _base_parser(
    doc: str | None, *, lookback: int | None, with_from: bool = True, to_dest: str = "day_to"
) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=doc)
    if with_from:
        p.add_argument("--from", dest="day_from", type=parse_day)
    p.add_argument("--to", dest=to_dest, type=parse_day)
    if lookback is not None:
        p.add_argument("--lookback", type=int, default=lookback)
    p.add_argument("--coverage-only", action="store_true")
    return p


def chunk_cli(
    doc: str | None, *, lookback: int, chunk_days: int, run_fn: Any, extra_args: Any = None
) -> int:
    p = _base_parser(doc, lookback=lookback)
    p.add_argument("--chunk-days", type=int, default=chunk_days)
    p.add_argument("--sleep", type=float, default=0.5)
    if extra_args:
        extra_args(p)
    a = p.parse_args()
    if a.coverage_only:
        return run_cli(lambda: run_fn(a, None))
    hi = a.day_to or date.today()
    lo = a.day_from or (hi - timedelta(days=a.lookback - 1))
    if lo > hi or a.chunk_days <= 0 or a.lookback <= 0 or a.sleep < 0:
        print("✘ 参数非法", file=sys.stderr)
        return 1
    return run_cli(lambda: run_fn(a, chunk_windows(lo, hi, a.chunk_days)))


def print_coverage_table(covs: Sequence[Any], *, col_width: int = 28, **kw: Any) -> int:
    show_m, fail_n = kw.get("show_missing", True), kw.get("fail_null", False)
    tail = f"{'miss':>7}  reasons" if show_m else "  reasons / pending"
    hdr = f"{'metric_key':<{col_width}}{'from':<11}{'to':<11}{'rows':>6}{'cov':>8}{'null':>6}{tail}"
    print(f"\n=== 覆盖率对账 ===\n{hdr}\n" + "-" * len(hdr))
    bad = []
    for c in covs:
        ok_n = getattr(c, "covered_days", getattr(c, "covered_periods", 0))
        null_n = getattr(c, "null_days", getattr(c, "null_periods", 0))
        pend = getattr(c, "pending_reason", None)
        note = f"PENDING: {pend}" if pend else json.dumps(c.missing_reasons, ensure_ascii=False)
        miss = f"{len(c.missing_days):>7}" if show_m else ""
        a = f"{c.metric_key:<{col_width}}{str(c.period_from or '—'):<11}"
        print(f"{a}{str(c.period_to or '—'):<11}{c.rows:>6}{ok_n:>8}{null_n:>6}{miss}  {note}")
        if fail_n and null_n and not c.missing_reasons:
            bad.append(c.metric_key)
    if bad:
        print("\n✘ NULL 行无 missing_reason：" + "; ".join(bad), file=sys.stderr)
    return 1 if bad else 0


async def run_pit_audit(
    db: AsyncSession, *, window_lo: date | None, window_hi: date | None, **kw: Any
) -> int:
    from app.services import market_activity_service as activity

    lo, hi = window_lo or date(1900, 1, 1), window_hi or date(2999, 12, 31)
    audit = await activity.pit_audit(db, lo, hi)
    keys = set(kw["filter_keys"]) if kw.get("filter_keys") is not None else None
    if not (mine := [r for r in audit if keys is None or r.metric_key in keys]):
        print("\n✘ PIT 审计：窗口内无行", file=sys.stderr)
        return 1
    w = kw.get("col_width", 32)
    hdr = f"{'metric_key':<{w}}{'rows':>7}{'published_at':>15}{'caliber':>10}  calibers"
    print(f"\n=== PIT / 口径审计（{lo} … {hi}）===\n{hdr}\n" + "-" * len(hdr))
    for r in mine:
        cals = ",".join(r.calibers) or "—"
        print(
            f"{r.metric_key:<{w}}{r.rows:>7}{r.with_published_at:>15}{r.with_caliber:>10}  {cals}"
        )
    if bad := [f"{r.metric_key}({r.with_published_at}/{r.rows})" for r in mine if not r.ok]:
        print("\n✘ PIT 审计不通过：" + "; ".join(bad), file=sys.stderr)
        return 1
    if kw.get("warn_others", True) or kw.get("warn_whole", False):
        scope = await activity.pit_audit(db) if kw.get("warn_whole") else audit
        if other := [f"{r.metric_key}({r.with_published_at}/{r.rows})" for r in scope if not r.ok]:
            print("\n⚠ PIT 告警：" + "; ".join(other), file=sys.stderr)
    return 0


async def range_upsert(
    db: AsyncSession, args: Any, latest_fn: Any, upsert_fn: Any, *, require_trade_days: bool = False
) -> tuple[date, date] | None:
    if (hi := args.day_to or await latest_fn(db)) is None:
        print("✘ 无可用最新日期底座", file=sys.stderr)
        return None
    lo = args.day_from or (hi - timedelta(days=args.lookback))
    if lo > hi:
        print(f"✘ --from {lo} 晚于 --to {hi}", file=sys.stderr)
        return None
    st = await upsert_fn(db, lo, hi)
    await db.commit()
    print(json.dumps(st.as_dict(), ensure_ascii=False, indent=2))
    if not st.rows_upserted or (require_trade_days and not st.trade_days):
        print("✘ 区间内无落库或无交易日", file=sys.stderr)
        return None
    return lo, hi


def metric_cli(
    doc: str | None, *, default_lookback: int | None, upsert_fn: Any, coverage_fn: Any, **kw: Any
) -> int:
    p = _base_parser(
        doc,
        lookback=default_lookback,
        with_from=kw.get("with_from", True),
        to_dest=kw.get("to_dest", "day_to"),
    )
    p.add_argument("--coverage-from", type=parse_day)
    p.add_argument("--coverage-to", type=parse_day)
    if extra := kw.get("extra_args"):
        extra(p)
    a = p.parse_args()
    err = (
        "--lookback 须 > 0"
        if default_lookback is not None and a.lookback <= 0
        else (kw["validate"](a) if kw.get("validate") else None)
    )
    if err:
        print(f"✘ {err}", file=sys.stderr)
        return 1

    async def _run() -> int:
        from app.core.database import async_session_factory

        lo, hi = a.coverage_from, a.coverage_to
        async with async_session_factory() as db:
            if not a.coverage_only:
                if (bounds := await upsert_fn(db, a)) is None:
                    return 1
                lo, hi = bounds
            cov = await coverage_fn(db, lo, hi)
            ckw = {k: kw[k] for k in ("col_width", "show_missing", "fail_null") if k in kw}
            if print_coverage_table(cov, **ckw) or ((post := kw.get("post_cov_fn")) and post(cov)):
                return 1
            if (pit := kw.get("pit_audit_kw")) is not None:
                return await run_pit_audit(db, window_lo=lo, window_hi=hi, **pit)
        return 0

    return run_cli(_run)
