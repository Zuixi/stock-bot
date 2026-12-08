"""Pluggable content extraction contract & deterministic rule classifiers.

AI/LLM extractors are intentionally deferred: this module establishes the
protocol, slot registry, and deterministic rule/structured extractors so future
LLM extractors can plug in without changing database tables or API shapes.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.content import ContentItem

ExtractionMode = Literal["structured", "rule", "llm", "none"]
SlotStatus = Literal["ready", "not_extracted", "disabled"]
ImpactLevel = Literal["high", "normal"]

INQUIRY_RE = re.compile(r"(问询函|关注函|监管工作函|监管函|纪律处分|行政监管)")
FORECAST_RE = re.compile(r"(业绩预告|业绩快报|业绩修正)")
PERIODIC_RE = re.compile(
    r"(年度报告|半年度报告|第一季度报告|第三季度报告|一季度报告|三季度报告|年报|半年报|季报)"
)

_ADHOC_TAG_RULES: tuple[tuple[str, re.Pattern[str], bool], ...] = (
    ("回购", re.compile(r"回购"), True),
    ("增持", re.compile(r"增持"), True),
    ("减持", re.compile(r"减持"), True),
    ("分红送转", re.compile(r"(权益分派|分红|派息|送转|利润分配)"), True),
    ("定增募资", re.compile(r"(向特定对象发行|非公开发行|定增|配股|可转债)"), True),
    ("并购重组", re.compile(r"(收购|并购|重大资产重组|资产出售|合并)"), True),
    ("重大合同", re.compile(r"(重大合同|中标|框架协议|战略合作)"), True),
    ("控制权变更", re.compile(r"(实际控制人变更|控股股东变更|控制权变更|一致行动)"), True),
    ("股权激励", re.compile(r"(股权激励|员工持股|限制性股票)"), False),
    ("股份质押", re.compile(r"(质押|解除质押|司法冻结)"), True),
    ("解禁流通", re.compile(r"(限售股|解除限售|上市流通)"), False),
)

_FORECAST_TAG_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("预增", re.compile(r"(预增|扭亏|大幅上升|增长)")),
    ("预亏/预减", re.compile(r"(预亏|首亏|续亏|预减|下降)")),
    ("业绩快报", re.compile(r"业绩快报")),
)

_PERIOD_TAG_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("年报", re.compile(r"(年度报告|年报)")),
    ("半年报", re.compile(r"(半年度报告|半年报|中期报告)")),
    ("三季报", re.compile(r"(第三季度报告|三季度报告|三季报)")),
    ("一季报", re.compile(r"(第一季度报告|一季度报告|一季报)")),
)

_RATING_CHANGE_LABELS: dict[str, str] = {
    "0": "上调",
    "1": "下调",
    "2": "首次覆盖",
    "3": "维持",
    "4": "无变动",
}


@dataclass(frozen=True)
class ExtractionSlot:
    key: str
    mode: ExtractionMode
    status: SlotStatus
    note: str | None = None


@dataclass(frozen=True)
class ExtractionResult:
    extracted_patch: dict[str, Any] = field(default_factory=dict)
    metrics: list[dict[str, Any]] = field(default_factory=list)
    confidence: float | None = None
    extract_version: int = 1


class ContentExtractor(Protocol):
    """Protocol for deterministic and future LLM content extractors."""

    name: str
    extract_version: int
    supported_types: frozenset[str]

    async def extract(self, db: AsyncSession, item: ContentItem) -> ExtractionResult: ...


EXTRACTOR_REGISTRY: dict[str, ContentExtractor] = {}


def register_extractor(extractor: ContentExtractor) -> None:
    EXTRACTOR_REGISTRY[extractor.name] = extractor


def rating_change_label(value: float | None, value_text: str | None) -> str | None:
    if value_text and value_text.strip():
        s = value_text.strip()
        return _RATING_CHANGE_LABELS.get(s, s)
    if value is not None:
        key = str(int(value)) if float(value).is_integer() else str(value)
        return _RATING_CHANGE_LABELS.get(key, key)
    return None


def classify_fine_subtype(
    content_type: str, title: str, extracted: Mapping[str, Any] | None
) -> str:
    ext = extracted or {}
    raw_sub = str(ext.get("subtype") or "").strip().lower()
    if content_type == "announcement":
        if raw_sub in {"periodic", "adhoc", "forecast", "inquiry"}:
            return raw_sub
        if INQUIRY_RE.search(title):
            return "inquiry"
        if FORECAST_RE.search(title):
            return "forecast"
        if raw_sub == "report" or PERIODIC_RE.search(title):
            return "periodic"
        return "adhoc"
    if content_type == "report":
        return raw_sub if raw_sub in {"broker", "association", "third_party"} else "broker"
    if content_type == "association":
        return "association"
    if content_type == "third_party":
        return "third_party"
    if content_type == "policy":
        return raw_sub if raw_sub in {"central", "ministry", "local", "regulatory"} else "ministry"
    if content_type == "news":
        return raw_sub or "flash"
    if content_type == "inquiry":
        return "inquiry"
    return raw_sub or content_type


def extract_rule_tags(
    content_type: str,
    fine_subtype: str,
    title: str,
    extracted: Mapping[str, Any] | None,
    metrics: Sequence[Any],
) -> list[str]:
    tags: list[str] = []
    if content_type == "announcement":
        if fine_subtype == "inquiry":
            tags.append("监管问询")
            if "回复" in title:
                tags.append("已回复")
            if "关注函" in title:
                tags.append("关注函")
            elif "监管工作函" in title or "监管函" in title:
                tags.append("监管函")
        elif fine_subtype == "forecast":
            for label, pat in _FORECAST_TAG_RULES:
                if pat.search(title):
                    tags.append(label)
            if not tags:
                tags.append("业绩变动")
        elif fine_subtype == "periodic":
            for label, pat in _PERIOD_TAG_RULES:
                if pat.search(title):
                    tags.append(label)
                    break
            if any(getattr(m, "metric_key", None) in {"revenue", "net_profit"} for m in metrics):
                tags.append("核心财务已对齐")
        else:
            for label, pat, _ in _ADHOC_TAG_RULES:
                if pat.search(title):
                    tags.append(label)
                if len(tags) >= 3:
                    break
    elif content_type == "report":
        rc_metric = next(
            (m for m in metrics if getattr(m, "metric_key", None) == "rating_change"), None
        )
        rc_val = (
            getattr(rc_metric, "value", None)
            if rc_metric
            else (extracted or {}).get("rating_change")
        )
        rc_txt = getattr(rc_metric, "value_text", None) if rc_metric else None
        lbl = rating_change_label(
            float(rc_val) if isinstance(rc_val, int | float) else None,
            rc_txt if isinstance(rc_txt, str) else None,
        )
        if lbl in {"上调", "下调", "首次覆盖"}:
            tags.append(f"评级{lbl}")
        if any(
            getattr(m, "metric_key", None) == "target_price" and getattr(m, "value", None)
            for m in metrics
        ):
            tags.append("含目标价")
    elif content_type == "policy":
        if fine_subtype == "central":
            tags.append("中央顶层")
        elif fine_subtype == "regulatory":
            tags.append("监管处罚")
    elif content_type == "news":
        if (extracted or {}).get("important"):
            tags.append("要闻")
    return tags


def classify_impact(
    content_type: str,
    fine_subtype: str,
    title: str,
    extracted: Mapping[str, Any] | None,
    metrics: Sequence[Any],
) -> ImpactLevel:
    if content_type == "announcement":
        if fine_subtype in {"inquiry", "forecast", "periodic"}:
            return "high"
        for _, pat, is_high in _ADHOC_TAG_RULES:
            if is_high and pat.search(title):
                return "high"
        return "normal"
    if content_type == "report":
        rc_metric = next(
            (m for m in metrics if getattr(m, "metric_key", None) == "rating_change"), None
        )
        rc_val = (
            getattr(rc_metric, "value", None)
            if rc_metric
            else (extracted or {}).get("rating_change")
        )
        if rc_val is not None and str(
            int(rc_val)
            if isinstance(rc_val, int | float) and float(rc_val).is_integer()
            else rc_val
        ) in {"0", "1", "2"}:
            return "high"
        if any(
            getattr(m, "metric_key", None) == "target_price" and getattr(m, "value", None)
            for m in metrics
        ):
            return "high"
        return "normal"
    if content_type == "policy":
        return "high" if fine_subtype in {"central", "regulatory"} else "normal"
    if content_type == "news":
        return "high" if bool((extracted or {}).get("important")) else "normal"
    return "normal"


def build_extraction_meta(
    content_type: str,
    fine_subtype: str,
    extracted: Mapping[str, Any] | None,
    metrics: Sequence[Any],
) -> dict[str, Any]:
    """Describe deterministic extraction coverage & deferred AI extension slots."""
    ext = extracted or {}
    has_structured_metrics = len(metrics) > 0
    if content_type == "announcement" and fine_subtype == "periodic":
        mode: ExtractionMode = "structured" if has_structured_metrics else "rule"
        slots = {
            "financial_core": "ready" if has_structured_metrics else "not_extracted",
            "ai_summary": "disabled",
        }
    elif content_type == "report":
        has_core = bool(isinstance(ext.get("core_view"), str) and ext["core_view"].strip())
        mode = "structured" if has_structured_metrics else "none"
        slots = {
            "quant_meta": "ready" if has_structured_metrics else "not_extracted",
            "core_view": "ready" if has_core else "not_extracted",
        }
    elif content_type == "announcement":
        mode = "rule"
        slots = {
            "rule_classification": "ready",
            "ai_event_elements": "disabled",
        }
    elif content_type == "policy":
        mode = "rule"
        slots = {
            "policy_level_rule": "ready",
            "ai_industry_impact": "disabled",
        }
    else:
        mode = "rule"
        slots = {"rule_entities": "ready", "ai_sentiment": "disabled"}

    return {
        "mode": mode,
        "ai_enabled": False,
        "slots": slots,
    }
