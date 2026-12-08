"""Ingestion pipeline: fetch → replay → validate → quarantine → persist → seal (P5)."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.data_quality import IngestBatch, IngestQuarantine
from app.services.data_saver import DataSaver
from app.services.universe_ingest import AnyDict, Sess, _to_builtin

logger = logging.getLogger(__name__)
REASON_SCHEMA_MISSING_COLUMN, REASON_REQUIRED_NULL = "schema.missing_column", "value.required_null"
REASON_OUT_OF_RANGE, REASON_DUPLICATE_KEY = "value.out_of_range", "key.duplicate"
REASON_UNKNOWN_KEY, REASON_CROSS_FIELD = "mapping.unknown_key", "cross_field.inconsistent"
_BATCH_UPDATE_COLS = (
    "raw_path content_hash rows_fetched rows_accepted "
    "rows_quarantined status error finished_at".split()
)
_BATCH_DEFAULTS: AnyDict = {
    "rows_quarantined": 0,
    "status": "accepted",
    "raw_path": None,
    "content_hash": None,
    "error": None,
}


@dataclass(frozen=True)
class FieldRule:
    column: str
    required: bool = False
    dtype: str | None = None
    min: float | None = None
    max: float | None = None
    enum: tuple[str, ...] | None = None


@dataclass(frozen=True)
class RowRules:
    required_columns: tuple[str, ...] = ()
    fields: tuple[FieldRule, ...] = ()
    unique_key: tuple[str, ...] | None = None


@dataclass
class ValidationOutcome:
    accepted: pd.DataFrame
    rejected: list[AnyDict] = field(default_factory=list)
    schema_error: str | None = None


@dataclass(frozen=True)
class IngestSpec:
    domain: str
    business_date: date
    source: str
    api_name: str
    params: AnyDict = field(default_factory=dict)
    capture_kind: str = "eod_full"
    rules: RowRules | None = None
    allow_replay: bool = True

    @property
    def params_hash(self) -> str:
        return _params_hash(self.params)


@dataclass
class IngestResult:
    domain: str
    business_date: date
    status: str
    rows_fetched: int = 0
    rows_accepted: int = 0
    rows_quarantined: int = 0
    batch_id: int | None = None
    raw_path: str | None = None
    reason: str | None = None


def _jsonable_row(row: pd.Series) -> AnyDict:
    return {
        str(k): (v.isoformat() if hasattr(v, "isoformat") else _to_builtin(v))
        for k, v in row.items()
    }


def _row_reason(row: pd.Series, rules: RowRules, seen: set[tuple[str, ...]]) -> str | None:
    for r in rules.fields:
        v = row.get(r.column)
        if (
            v is None
            or (isinstance(v, float) and pd.isna(v))
            or str(v).strip().lower() in ("", "nan")
        ):
            if r.required:
                return f"{REASON_REQUIRED_NULL}:{r.column}"
            continue
        if r.dtype in ("int", "float"):
            try:
                num = float(v)
                if (r.min is not None and num < r.min) or (r.max is not None and num > r.max):
                    return f"{REASON_OUT_OF_RANGE}:{r.column}"
            except (TypeError, ValueError):
                return f"{REASON_OUT_OF_RANGE}:{r.column}"
        if r.enum is not None and str(v) not in r.enum:
            return f"{REASON_OUT_OF_RANGE}:{r.column}"
    if rules.unique_key:
        key = tuple(str(row.get(k, "")) for k in rules.unique_key)
        if key in seen:
            return f"{REASON_DUPLICATE_KEY}:{','.join(rules.unique_key)}"
        seen.add(key)
    return None


def validate_rows(df: pd.DataFrame, rules: RowRules | None) -> ValidationOutcome:
    if rules is None:
        return ValidationOutcome(accepted=df)
    if missing := [c for c in rules.required_columns if c not in df.columns]:
        return ValidationOutcome(
            df.iloc[0:0], [], f"{REASON_SCHEMA_MISSING_COLUMN}:{','.join(missing)}"
        )
    acc, rej, seen = [], [], set[tuple[str, ...]]()
    for idx, row in df.iterrows():
        if (reason := _row_reason(row, rules, seen)) is None:
            acc.append(idx)
        else:
            uk = rules.unique_key
            rk = "|".join(str(row.get(k, "")) for k in uk) if uk else None
            r1 = {"reason_code": reason.split(":")[0], "row_key": rk}
            rej.append({**r1, "payload": _jsonable_row(row), "detail": reason})
    return ValidationOutcome(df.loc[acc] if acc else df.iloc[0:0], rej)


async def record_batch(
    db: Sess, *, domain: str, business_date: date, source: str, capture_kind: str, **kw: Any
) -> int:
    params = kw.pop("params")
    b0: AnyDict = {
        "domain": domain,
        "business_date": business_date,
        "source": source,
        "capture_kind": capture_kind,
    }
    vals: AnyDict = {
        **_BATCH_DEFAULTS,
        **kw,
        **b0,
        "params_hash": _params_hash(params),
        "finished_at": func.now(),
    }
    upd = {c: text(f"excluded.{c}") for c in _BATCH_UPDATE_COLS}
    stmt = (
        pg_insert(IngestBatch)
        .values(**vals)
        .on_conflict_do_update(constraint="uq_ingest_batches_partition", set_=upd)
    )
    return int((await db.execute(stmt.returning(IngestBatch.id))).scalar_one())


async def record_quarantine(
    db: Sess, *, batch_id: int, domain: str, business_date: date, rejected: Sequence[AnyDict]
) -> None:
    if rejected:
        b = {"batch_id": batch_id, "domain": domain, "business_date": business_date}
        rows = [
            IngestQuarantine(
                **b,
                reason_code=str(i["reason_code"]),
                row_key=i.get("row_key"),
                payload=i["payload"],
            )
            for i in rejected
        ]
        db.add_all(rows)


async def sealed_rows(
    db: Sess,
    *,
    domain: str,
    business_date: date,
    source: str | None = None,
    capture_kind: str | None = None,
    min_rows: int = 1,
) -> int:
    b = IngestBatch
    conds = (
        b.domain == domain,
        b.business_date == business_date,
        b.status.in_(("accepted", "replayed")),
        b.rows_accepted >= min_rows,
    )
    q = select(b.rows_accepted).where(*conds)
    if source:
        q = q.where(b.source == source)
    if capture_kind:
        q = q.where(b.capture_kind == capture_kind)
    return int(
        (
            await db.execute(q.order_by(b.finished_at.desc().nullslast()).limit(1))
        ).scalar_one_or_none()
        or 0
    )


async def should_skip(
    db: Sess, *, domain: str, business_date: date, db_rows: int, **kw: Any
) -> bool:
    try:
        sealed = await sealed_rows(db, domain=domain, business_date=business_date, **kw)
    except Exception:  # noqa: BLE001
        logger.debug(f"seal lookup unavailable; not skipping {domain} {business_date}")
        return False
    return sealed > 0 and sealed == db_rows


Fetcher = Callable[[], Awaitable[pd.DataFrame]]
Parser = Callable[[pd.DataFrame], pd.DataFrame]
Persister = Callable[[Sess, pd.DataFrame], Awaitable[int]]
ExpectationHook = Callable[[Sess, IngestSpec], Awaitable[bool]]


class IngestPipeline:
    """单分区摄取编排器：fetch → replay → validate → quarantine → persist → seal。"""

    def __init__(
        self, *, saver: DataSaver | None = None, lock: bool = True, engine: Any = None
    ) -> None:
        self.saver, self.lock, self._engine = saver or DataSaver(), lock, engine

    async def run(
        self,
        db: Sess,
        spec: IngestSpec,
        *,
        fetch: Fetcher,
        parse: Parser | None = None,
        persist: Persister,
        count_rows: Callable[[Sess, date], Awaitable[int]] | None = None,
        expectations: ExpectationHook | None = None,
    ) -> IngestResult:
        base: AnyDict = {"domain": spec.domain, "business_date": spec.business_date}
        b_base: AnyDict = {**base, "capture_kind": spec.capture_kind, "params": spec.params}
        src, raw_path = spec.source, None

        async def _seal(st: str, f: int = 0, a: int = 0, q: int = 0, **kw: Any) -> IngestResult:
            err, ch, qrows = kw.get("err"), kw.get("ch"), kw.get("qrows")
            ret, bid_o = kw.get("ret") or st, kw.get("bid_o")
            m1: AnyDict = {
                "source": src,
                "rows_fetched": f,
                "rows_accepted": a,
                "rows_quarantined": q,
            }
            m2: AnyDict = {"status": st, "raw_path": raw_path, "content_hash": ch, "error": err}
            bid = await record_batch(db, **b_base, **m1, **m2)
            if qrows:
                await record_quarantine(db, batch_id=bid, **base, rejected=qrows)
            await db.commit()
            return IngestResult(
                spec.domain, spec.business_date, ret, f, a, q, bid_o or bid, raw_path, err
            )

        if count_rows is not None:
            db_rows = await count_rows(db, spec.business_date)
            if await should_skip(db, **base, db_rows=db_rows, capture_kind=spec.capture_kind):
                return IngestResult(
                    **base, status="skipped", rows_accepted=db_rows, reason="sealed"
                )
        lock_conn, lock_key = None, f"ingest:{spec.domain}:{spec.business_date}:{spec.source}"
        try:
            if self.lock:
                got, lock_conn = await self._acquire_lock(lock_key)
                if not got:
                    return IngestResult(**base, status="skipped", reason="locked")
            try:
                frame = await fetch()
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc}"
                logger.warning(f"INGEST fetch failed {spec.api_name}: {err}")
                day = spec.business_date.isoformat()
                frame = (
                    await self.saver.load_dataframe(spec.api_name, spec.params, day=day)
                    if spec.allow_replay
                    else None
                )
                if frame is None:
                    return await _seal("failed", err=err)
                src = "replay"
                logger.info(f"INGEST replayed {spec.api_name} from local JSONL")
            if src != "replay":
                exch = f"all_{spec.business_date:%Y%m%d}"
                raw_path = str(
                    await self.saver.save_dataframe(
                        spec.api_name, frame, spec.params, exchange=exch
                    )
                )
            parsed = (parse or (lambda fr: fr))(frame)
            out, n = validate_rows(parsed, spec.rules), len(parsed)
            if out.schema_error:
                qr = [
                    {
                        "reason_code": REASON_SCHEMA_MISSING_COLUMN,
                        "row_key": None,
                        "payload": _jsonable_row(r),
                    }
                    for _, r in parsed.iterrows()
                ]
                return await _seal("quarantined", n, 0, n, err=out.schema_error, qrows=qr)
            nr = len(out.rejected)
            p1: AnyDict = {
                "source": src,
                "rows_fetched": n,
                "rows_accepted": 0,
                "rows_quarantined": nr,
            }
            bid = await record_batch(db, **b_base, **p1, status="pending", raw_path=raw_path)
            try:
                acc = await persist(db, out.accepted)
                await record_quarantine(db, batch_id=bid, **base, rejected=out.rejected)
                await db.commit()
            except Exception as exc:  # noqa: BLE001
                await db.rollback()
                return await _seal("failed", n, err=f"{type(exc).__name__}: {exc}", bid_o=bid)
            exp_ok = await expectations(db, spec) if expectations is not None else True
            st = "partial" if (out.rejected or not exp_ok) else "accepted"
            fin = "replayed" if src == "replay" and st == "accepted" else st
            ch, ret = _content_hash(out.accepted), (fin if exp_ok else "partial")
            return await _seal(fin, n, acc, nr, ch=ch, ret=ret, bid_o=bid)
        finally:
            if lock_conn is not None:
                try:
                    await lock_conn.execute(
                        text("SELECT pg_advisory_unlock(hashtext(:k))"), {"k": lock_key}
                    )
                except Exception:  # noqa: BLE001
                    logger.warning(f"INGEST advisory unlock failed key={lock_key}")
                await lock_conn.close()

    async def _acquire_lock(self, key: str) -> tuple[bool, Any]:
        from app.core.database import engine as default_engine  # noqa: PLC0415

        try:
            conn = await (self._engine or default_engine).connect()
        except Exception:  # noqa: BLE001
            return True, None
        try:
            got = (
                await conn.execute(text("SELECT pg_try_advisory_lock(hashtext(:k))"), {"k": key})
            ).scalar()
        except Exception:  # noqa: BLE001
            await conn.close()
            return True, None
        if not got:
            await conn.close()
            return False, None
        return True, conn


def _sha(obj: Any, **kw: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, **kw).encode()
    ).hexdigest()


def _params_hash(p: dict[str, Any]) -> str:
    return _sha({str(k): str(v) for k, v in sorted(p.items())})


def _content_hash(df: pd.DataFrame) -> str | None:
    return None if df.empty else _sha([_jsonable_row(r) for _, r in df.iterrows()], default=str)
