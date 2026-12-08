"""有效研报判定规则（S3.7，纯函数，无 IO）。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

REPORT_RULES = {
    "require_quantitative": True,
    "require_industry": True,
    "dedup_by_rating_change": True,
}
QUANTITATIVE_METRIC_KEYS = frozenset(
    "rating rating_change target_price eps_forecast pe_forecast".split()
)
HUMAN_CONFIRMED, HUMAN_REJECTED = "confirmed", "rejected"
REASON_HUMAN_REJECTED, REASON_SUPERSEDED = "human_rejected", "superseded"
REASON_NO_QUANTITATIVE, REASON_INDUSTRY_MISMATCH = "no_quantitative_field", "industry_mismatch"
_s = lambda v: "" if v is None else str(v).strip()  # noqa: E731


@dataclass(frozen=True)
class ReportEvaluation:
    effective: bool
    reasons: list[str] = field(default_factory=list)


def evaluate_report(
    *,
    review_status: str,
    extracted: dict[str, Any],
    title: str,
    metrics: Sequence[Any],
    entities: Sequence[Any],
) -> ReportEvaluation:
    """判定研报是否有效并返回有序去重原因码（人工终态优先）。"""
    if (status := _s(review_status)) == HUMAN_CONFIRMED:
        return ReportEvaluation(effective=True, reasons=[])
    if status == HUMAN_REJECTED:
        return ReportEvaluation(effective=False, reasons=[REASON_HUMAN_REJECTED])

    ext, reasons = extracted or {}, []
    if REPORT_RULES.get("dedup_by_rating_change", True) and ext.get("superseded_by"):
        reasons.append(REASON_SUPERSEDED)
    has_q = any(
        getattr(m, "metric_key", None) in QUANTITATIVE_METRIC_KEYS
        and (getattr(m, "value", None) is not None or bool(_s(getattr(m, "value_text", None))))
        for m in metrics
    )
    if REPORT_RULES.get("require_quantitative", True) and not has_q:
        reasons.append(REASON_NO_QUANTITATIVE)
    ind = _s(ext.get("industry"))
    has_ind = any(
        getattr(e, "entity_type", None) == "industry" and _s(getattr(e, "entity_id", None))
        for e in entities
    ) or (bool(ind) and ind in (title or ""))
    if REPORT_RULES.get("require_industry", True) and not has_ind:
        reasons.append(REASON_INDUSTRY_MISMATCH)
    return ReportEvaluation(effective=not reasons, reasons=reasons)
