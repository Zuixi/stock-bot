"""定期报告 → content_metrics 的结构化 PIT join（S3.2，不解析 PDF，缺失不补零）。"""

from __future__ import annotations

import re
from datetime import date
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models.content import ContentEntity, ContentItem
from app.models.financial import FinancialReportVersion, IncomeStatementFacts
from app.models.stock import Stock
from app.repositories import content_repo
from app.services.universe_ingest import Sess, content_metric_row

_YEAR_RE = re.compile(r"(?<!\d)(\d{4})\s*年")
_PERIOD_KEYWORDS = (
    (("半年度报告", "半年报", "中期报告"), (6, 30)),
    (("第一季度报告", "一季度报告"), (3, 31)),
    (("第三季度报告", "三季度报告"), (9, 30)),
    (("年度报告", "年报"), (12, 31)),
)
_PERIOD_LABEL = {3: "Q1", 6: "H1", 9: "Q3", 12: "FY"}
_METRICS = (("revenue", "revenue"), ("n_income_attr_p", "net_profit"))
_ALL_MISSING = tuple(
    "no_stock_entity stock_not_found unparsed_report_period "
    "no_pit_financial_version revenue_missing net_profit_missing".split()
)


def parse_report_period(title: str) -> date | None:
    if not title or (m := _YEAR_RE.search(title)) is None:
        return None
    for keywords, (month, day) in _PERIOD_KEYWORDS:
        if any(kw in title for kw in keywords):
            return date(int(m.group(1)), month, day)
    return None


def _update_missing(
    content: ContentItem, reasons: list[str] | None = None, *, clear: bool = False
) -> None:
    cur = dict(content.extracted or {})
    ex = cur.get("missing_reason")
    if isinstance(ex, str) and ex:
        merged = ex.split(",")
    else:
        merged = [str(i) for i in ex] if isinstance(ex, list) else []
    if clear:
        merged = [r for r in merged if r not in _ALL_MISSING]
    merged += [r for r in (reasons or []) if r not in merged]
    if merged:
        cur["missing_reason"] = ",".join(merged)
    else:
        cur.pop("missing_reason", None)
    content.extracted = cur


async def upsert_financial_metrics_for_content(db: Sess, content_id: int) -> int:
    content = await db.get(ContentItem, content_id)
    if content is None or content.content_type != "announcement":
        return 0
    if (content.extracted or {}).get("subtype") != "report":
        return 0

    async def _fail(reason: str) -> int:
        _update_missing(content, [reason])
        await db.flush()
        return 0

    ce, frv = ContentEntity, FinancialReportVersion
    eq = select(ce).where(ce.content_id == content_id, ce.entity_type == "stock")
    if (
        entity := (await db.execute(eq.order_by(ce.entity_id).limit(1))).scalar_one_or_none()
    ) is None:
        return await _fail("no_stock_entity")
    symbol = entity.entity_id
    sq = select(Stock.id).where(Stock.symbol == symbol).order_by(Stock.id).limit(1)
    if (stock_id := (await db.execute(sq)).scalar_one_or_none()) is None:
        return await _fail("stock_not_found")
    if (period := parse_report_period(content.title)) is None:
        return await _fail("unparsed_report_period")
    pub_on = content.published_at.astimezone(ZoneInfo("Asia/Shanghai")).date()
    vq = select(frv).where(
        frv.stock_id == stock_id,
        frv.end_date == period,
        frv.comp_type == "1",
        frv.f_ann_date <= pub_on,
    )
    version = (
        await db.execute(vq.order_by(frv.f_ann_date.desc(), frv.id.desc()).limit(1))
    ).scalar_one_or_none()
    if version is None or version.f_ann_date is None:
        return await _fail("no_pit_financial_version")
    fq = select(IncomeStatementFacts).where(IncomeStatementFacts.report_version_id == version.id)
    facts = (await db.execute(fq)).scalar_one_or_none()
    plbl = f"{period.year}{_PERIOD_LABEL.get(period.month, f'Q{(period.month - 1) // 3 + 1}')}"
    ann_iso, rows, missing = version.f_ann_date.isoformat(), [], []
    for col, key in _METRICS:
        if (val := getattr(facts, col, None) if facts is not None else None) is None:
            missing.append(f"{key}_missing")
            continue
        s1 = {"kind": "structured", "table": "financial_report_versions", "key": version.id}
        span = {**s1, "ann_date": ann_iso, "quote": f"{key}={val}"}
        rows.append(
            content_metric_row(content_id, symbol, key, span, period=plbl, val=val, unit="CNY")
        )
    written = await content_repo.upsert_content_metrics(db, rows)
    _update_missing(content, missing, clear=True)
    await db.flush()
    return written
