"""Decision journal API (append-only: GET and POST only)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response

from app.api._routes import bind_get
from app.api.deps import CurrentUserDep, DbDep
from app.schemas import journal as sj
from app.services import journal_service as svc

router, _NS = APIRouter(), globals()
DISCLAIMER = "决策日志记录的是你自己的判断，不构成投资建议；结果统计不代表未来表现。"
_E_COLS = "id symbol kind bet_type confidence thesis horizon_days created_at due_on".split()


def _entry_out(row: svc.JournalRow, evaluation: dict | None = None) -> sj.JournalEntryOut:
    e = row.entry
    return sj.JournalEntryOut(
        **{k: getattr(e, k) for k in _E_COLS},
        position_size=e.position_size or "none",
        reviewable=svc.reviewable(e),
        invalidation=e.invalidation or {},
        snapshot=e.snapshot or {},
        status=row.status,
        snapshot_summary=svc.snapshot_line(e.snapshot),
        review=None if row.review is None else sj.JournalReviewOut.model_validate(row.review),
        evaluation=None if evaluation is None else sj.JournalEvaluationOut(**evaluation),
        peer_history=(e.snapshot or {}).get("peer_history"),
    )


for _p, _n, _fn, _cls in (
    ("/summary", "get_journal_summary", "summary", sj.JournalSummaryOut),
    ("/stats", "get_journal_stats", "stats", sj.JournalStatsOut),
):

    def _mk(fn: str = _fn, cls: type = _cls) -> object:
        async def _ep(db: DbDep, user: CurrentUserDep) -> object:
            assert user.user_id is not None
            return cls(**await getattr(svc, fn)(db, user.user_id))

        return _ep

    bind_get(router, _NS, _p, _n, _mk(), _cls)


@router.get("/export")
async def export_journal_entries(
    db: DbDep, user: CurrentUserDep, format_: Literal["json", "csv"] = Query("json", alias="format")
) -> Response:
    assert user.user_id is not None
    rows = await svc.export_rows(db, user.user_id)
    fn = f"journal-{svc.today_sh().isoformat()}.{format_}"
    hdr = {"Content-Disposition": f'attachment; filename="{fn}"'}
    if format_ == "csv":
        return Response(svc.export_csv(rows), media_type="text/csv; charset=utf-8", headers=hdr)
    return Response(svc.export_json(rows), media_type="application/json", headers=hdr)


@router.get("", response_model=sj.JournalListOut)
async def list_journal_entries(
    db: DbDep, user: CurrentUserDep, status_filter: str | None = Query(None, alias="status")
) -> sj.JournalListOut:
    assert user.user_id is not None
    if status_filter is not None and status_filter not in svc.STATUSES:
        raise HTTPException(422, f"status 只接受 {list(svc.STATUSES)}")
    rows = await svc.list_entries(db, user.user_id, status=status_filter)
    summary = await svc.status_counts(db, user.user_id)
    expected = summary["total"] if status_filter is None else summary[status_filter]
    due = [r.entry for r in rows if r.status == "due"]
    evals = await svc.evaluate_entries(db, due) if due else {}
    return sj.JournalListOut(
        items=[_entry_out(r, evals.get(r.entry.id)) for r in rows],
        snapshot_summary=summary,
        truncated=len(rows) < expected,
        status=status_filter,
        disclaimer=DISCLAIMER,
    )


@router.post("", response_model=sj.JournalEntryOut, status_code=201)
async def create_journal_entry(
    payload: sj.JournalEntryCreate, db: DbDep, user: CurrentUserDep
) -> sj.JournalEntryOut:
    assert user.user_id is not None
    entry = await svc.create_entry(db, user.user_id, payload)
    return _entry_out(svc.JournalRow(entry=entry, review=None, status="open"))


@router.get("/{entry_id}", response_model=sj.JournalEntryOut)
async def get_journal_entry(entry_id: int, db: DbDep, user: CurrentUserDep) -> sj.JournalEntryOut:
    assert user.user_id is not None
    try:
        row = await svc.get_entry(db, user.user_id, entry_id)
    except svc.EntryNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    ev = None if row.status == "open" else await svc.evaluate_entry(db, row.entry)
    return _entry_out(row, ev)


@router.post("/{entry_id}/review", response_model=sj.JournalReviewOut, status_code=201)
async def review_journal_entry(
    entry_id: int, payload: sj.JournalReviewCreate, db: DbDep, user: CurrentUserDep
) -> sj.JournalReviewOut:
    assert user.user_id is not None
    try:
        rev = await svc.review_entry(
            db, user.user_id, entry_id, verdict=payload.verdict, note=payload.note
        )
    except svc.EntryNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except svc.AlreadyReviewed as exc:
        raise HTTPException(409, str(exc)) from exc
    except (svc.NotReviewable, svc.NotDueYet, svc.EvaluationNotReady) as exc:
        raise HTTPException(422, str(exc)) from exc
    return sj.JournalReviewOut.model_validate(rev)
