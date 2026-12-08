"""S1.4 申万行业三级下钻（SCD2 分类归属 + 7 项行情字段聚合）。"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any, TypeAlias, cast

from sqlalchemy import text

from app.core.redis import CacheClient
from app.schemas import sw_drilldown as sd
from app.services import market_day_service
from app.services import sw_member_scd2_service as scd2
from app.services.market_data_service import _today_sh
from app.services.universe_ingest import AnyDict, OptDate, Sess
from app.services.universe_ingest import to_float as _f

logger = logging.getLogger(__name__)
_CACHE_TTL, _AMOUNT_TO_YUAN = 300, 1000.0
MEMBER_SOURCE_LEVEL, MEMBER_SOURCE_ROLLUP = "level", "rollup"
SCD2_NO_DATA_NOTE = (
    "SCD2 分类归属尚无数据：sw_industry_member_periods 为空。"
    "请先运行 backend/scripts/ingest_sw_member_periods.py。"
    "本响应中的成分一律为空——这不代表当日无成分。"
)
SCD2_STALE_NOTE = "分类归属口径日（最近一次完整 ingest）早于行情口径日，成分可能已变更。"
ROLLUP_NOTE = (
    "本节点自身层级在 sw_industry_member_periods 中没有记录，成分退回"
    "「其下 L3 的并集」估算；该并集**不等于**上游该指数的成分（实测 24/31 个一级行业偏少），"
    "成交额/换手率等聚合同样偏少。请补跑 ingest（默认已灌全部三级）。"
)
_EXACT_SQL = (
    "SELECT m.symbol, m.stock_code, m.stock_name, m.industry_code AS node_code, "
    "m.effective_from, m.effective_to FROM sw_industry_member_periods m "
    "WHERE m.industry_code = :scope_code AND m.effective_from <= :asof "
    "AND (m.effective_to IS NULL OR :asof < m.effective_to)"
)
_ROLLUP_SQL = (
    "SELECT DISTINCT ON (m.symbol) m.symbol, m.stock_code, m.stock_name, "
    "m.industry_code AS node_code, m.effective_from, m.effective_to "
    "FROM sw_industry_member_periods m "
    "JOIN sw_industry_classes c3 ON c3.industry_code = m.industry_code AND c3.level = 3 "
    "JOIN sw_industry_classes c2 ON c2.industry_code = c3.parent_code AND c2.level = 2 "
    "JOIN sw_industry_classes c1 ON c1.industry_code = c2.parent_code AND c1.level = 1 "
    "WHERE (:l1 = '' OR c1.industry_code = :l1) AND (:l2 = '' OR c2.industry_code = :l2) "
    "AND (:l3 = '' OR m.industry_code = :l3) AND m.effective_from <= :asof "
    "AND (m.effective_to IS NULL OR :asof < m.effective_to) ORDER BY m.symbol, m.effective_from"
)
_JOIN_SQL = (
    "FROM members m LEFT JOIN stocks st ON st.symbol = m.symbol "
    "LEFT JOIN daily_quotes q ON q.stock_id = st.id AND q.trade_date = :trade_date "
    "LEFT JOIN daily_basic_indicators b ON b.stock_id = st.id AND b.trade_date = :trade_date"
)


def _wavg(v: str, w: str, ex: str = "") -> str:
    c = f"{v} IS NOT NULL AND {w} IS NOT NULL{ex}"
    return f"sum({v} * {w}) FILTER (WHERE {c}) / NULLIF(sum({w}) FILTER (WHERE {c}), 0)"


_AMP = "q.high IS NOT NULL AND q.low IS NOT NULL AND q.pre_close > 0"
_MEDS = ", ".join(
    f"percentile_cont(0.5) WITHIN GROUP (ORDER BY q.{c}) AS median_{c}"
    for c in ("open", "high", "low", "close")
)
_AGG_BODY = (
    "SELECT count(*) AS member_count, count(q.close) AS quoted_count, "
    "count(*) FILTER (WHERE q.pct_chg > 0) AS up_count, "
    "count(*) FILTER (WHERE q.pct_chg < 0) AS down_count, "
    f"{_MEDS}, {_wavg('q.pct_chg', 'q.amount')} AS pct_chg_weighted, "
    f"count(q.pct_chg) AS pct_chg_covered, {_wavg('b.turnover_rate', 'q.amount')} "
    "AS turnover_rate_weighted, count(b.turnover_rate) AS turnover_rate_covered, "
    "sum(q.volume) FILTER (WHERE q.volume IS NOT NULL) AS sum_volume, "
    f"count(q.volume) AS volume_covered, {_wavg('b.volume_ratio', 'q.volume', ' AND q.volume > 0')}"
    " AS volume_ratio_weighted, count(b.volume_ratio) AS volume_ratio_covered, "
    f"avg((q.high - q.low) / NULLIF(q.pre_close, 0) * 100) FILTER (WHERE {_AMP}) AS amplitude, "
    f"count(*) FILTER (WHERE {_AMP}) AS amplitude_covered, "
    "sum(q.amount * :amount_to_yuan) FILTER (WHERE q.amount IS NOT NULL) AS sum_amount_all, "
    "count(q.amount) AS amount_covered"
)
_EXISTS_SQL = text(
    "SELECT EXISTS (SELECT 1 FROM sw_industry_member_periods "
    "WHERE industry_code = :scope_code) AS has_rows"
)
_CLS = "SELECT industry_code, industry_name, level, parent_code FROM sw_industry_classes"
_CHILDREN_SQL = text(f"{_CLS} WHERE parent_code IS NOT DISTINCT FROM :p ORDER BY industry_code")
_NODE_SQL = text(f"{_CLS} WHERE industry_code = :code AND level = :level")
_ANC_SQL = text(
    "WITH RECURSIVE up AS (SELECT industry_code, parent_code, level FROM sw_industry_classes "
    "WHERE industry_code = :code UNION ALL SELECT c.industry_code, c.parent_code, c.level "
    "FROM sw_industry_classes c JOIN up ON c.industry_code = up.parent_code) "
    "SELECT level, industry_code FROM up WHERE level IN (1, 2)"
)
_Q_INTS = (
    "member_count quoted_count up_count down_count pct_chg_covered turnover_rate_covered "
    "volume_covered volume_ratio_covered amplitude_covered amount_covered".split()
)
_QF_SPEC = (
    "pct_chg_weighted:pct_chg_weighted turnover_rate_weighted:turnover_rate_weighted "
    "volume:sum_volume volume_ratio_weighted:volume_ratio_weighted "
    "amplitude:amplitude amount:sum_amount_all"
)
_Q_FLTS = [tuple(p.split(":")) for p in _QF_SPEC.split()]
_M_FLTS = "open close pct_chg turnover_rate volume volume_ratio amount".split()
_COV_INTS = ("index_codes", "rows_inserted", "rows_updated", "zero_row_indices")
_i = lambda v: 0 if v is None else int(v)  # noqa: E731
_scd2_query_day = lambda as_of, trade_date: as_of or trade_date or _today_sh()  # noqa: E731
Cache = CacheClient | None
ItemOut: TypeAlias = sd.MarketIndustryLevelItemOut
QuoteOut: TypeAlias = sd.MarketIndustryQuoteOut
LevelOut: TypeAlias = sd.MarketIndustryLevelOut
MembersOut: TypeAlias = sd.MarketIndustryMembersOut


def assemble_quote(
    row: AnyDict,
    *,
    code: str,
    name: str,
    level: int,
    parent_code: str | None,
    member_source: str = "level",
) -> QuoteOut:
    km_v = {c: _f(row.get(f"median_{c}")) for c in ("open", "high", "low", "close")}
    km = sd.KlineMedianOut(quoted_count=_i(row.get("quoted_count")), **km_v)
    vals: AnyDict = {c: _i(row.get(c)) for c in _Q_INTS} | {
        dst: _f(row.get(src)) for dst, src in _Q_FLTS
    }
    note = ROLLUP_NOTE if member_source == MEMBER_SOURCE_ROLLUP else None
    m1: AnyDict = {"code": code, "name": name, "level": level, "parent_code": parent_code}
    m2: AnyDict = {
        "member_source": cast(Any, member_source),
        "member_source_note": note,
        "kline_median": km,
    }
    return QuoteOut(**m1, **m2, **vals)


def assemble_member(row: AnyDict) -> sd.MarketIndustryMemberOut:
    hi, lo, pre = _f(row.get("high")), _f(row.get("low")), _f(row.get("pre_close"))
    amp = round((hi - lo) / pre * 100, 4) if (hi is not None and lo is not None and pre) else None
    fs = {c: _f(row.get(c)) for c in _M_FLTS}
    m1: AnyDict = {
        "symbol": str(row["symbol"]),
        "stock_code": str(row["stock_code"]),
        "name": row.get("name"),
    }
    m2: AnyDict = {"effective_from": row["effective_from"], "effective_to": row.get("effective_to")}
    return sd.MarketIndustryMemberOut(
        **m1, **m2, quoted=row.get("close") is not None, high=hi, low=lo, amplitude=amp, **fs
    )


def scd2_note(*, available: bool, scd2_as_of: OptDate, as_of: OptDate) -> str | None:
    if not available:
        return SCD2_NO_DATA_NOTE
    return SCD2_STALE_NOTE if (scd2_as_of and as_of and scd2_as_of < as_of) else None


def _member_params(
    *, asof: date, trade_date: OptDate, scope_code: str, l1: str = "", l2: str = "", l3: str = ""
) -> AnyDict:
    p1 = {"asof": asof, "trade_date": trade_date, "scope_code": scope_code}
    return {**p1, "l1": l1, "l2": l2, "l3": l3, "amount_to_yuan": _AMOUNT_TO_YUAN}


async def _agg(db: Sess, params: AnyDict, src: str) -> AnyDict:
    cte = _EXACT_SQL if src == MEMBER_SOURCE_LEVEL else _ROLLUP_SQL
    sql = text(f"WITH members AS ({cte}) {_AGG_BODY} {_JOIN_SQL}")
    return dict((await db.execute(sql, params)).mappings().one())


async def _envelope(db: Sess, cache: Cache, as_of: OptDate) -> tuple[OptDate, date, AnyDict]:
    md = await market_day_service.resolve_latest_complete_day(db, cache=cache)
    day, quality, reason = (
        (None, "partial", "daily_quotes 为空（尚无行情入库）")
        if md is None
        else (md.day, md.quality, md.reason)
    )
    td, scd2_as_of, last = (
        as_of or day,
        await scd2.get_member_as_of(db),
        await scd2.get_last_run(db),
    )
    if last is None:
        cov = sd.Scd2CoverageOut()
    else:
        c1: AnyDict = {"last_run_as_of": last["as_of"], "last_run_status": last["status"]}
        c2: AnyDict = {"fully_ingested": bool(last["fully_ingested"]), "detail": last["detail"]}
        cov = sd.Scd2CoverageOut(**c1, **c2, **{k: _i(last[k]) for k in _COV_INTS})
    note = scd2_note(available=scd2_as_of is not None, scd2_as_of=scd2_as_of, as_of=td)
    e1: AnyDict = {"as_of": td, "as_of_quality": cast(Any, quality), "as_of_reason": reason}
    e2: AnyDict = {
        "scd2_as_of": scd2_as_of,
        "scd2_available": scd2_as_of is not None,
        "scd2_note": note,
    }
    return td, _scd2_query_day(as_of, td), {**e1, **e2, "scd2_coverage": cov}


async def _node(
    db: Sess,
    node: AnyDict,
    lv: int,
    pcode: str | None,
    asof: date,
    td: OptDate,
    pre: tuple[str, AnyDict] | None = None,
) -> ItemOut:
    code, name = node["industry_code"], node["industry_name"]
    if pre is not None:
        src, p = pre
    else:
        has = (await db.execute(_EXISTS_SQL, {"scope_code": code})).scalar()
        src = MEMBER_SOURCE_LEVEL if has else MEMBER_SOURCE_ROLLUP
        anc = {int(r[0]): str(r[1]) for r in (await db.execute(_ANC_SQL, {"code": code})).all()}
        l3 = code if lv == 3 else ""
        p = _member_params(
            asof=asof, trade_date=td, scope_code=code, l1=anc.get(1, ""), l2=anc.get(2, ""), l3=l3
        )
    m = assemble_quote(
        await _agg(db, p, src), code=code, name=name, level=lv, parent_code=pcode, member_source=src
    )
    return ItemOut(code=code, name=name, level=lv, stock_count=m.member_count, metrics=m)


async def _resolve_chain(db: Sess, c1: str, c2: str = "", c3: str = "") -> list[AnyDict]:
    chain: list[AnyDict] = []
    for lv, code, path in ((1, c1, c1), (2, c2, f"{c1}/{c2}"), (3, c3, f"{c1}/{c2}/{c3}")):
        if lv > 1 and not code:
            break
        r = (await db.execute(_NODE_SQL, {"code": code, "level": lv})).mappings().one_or_none()
        if r is None:
            raise LookupError(f"SW level{lv} {path} not found")
        nd = dict(r)
        if chain and nd["parent_code"] != chain[-1]["industry_code"]:
            par = chain[-1]["industry_code"]
            raise LookupError(
                f"SW level{lv} {code} 不属于 {par}（其 parent_code={nd['parent_code']}）"
            )
        chain.append(nd)
    return chain


async def get_level_items(
    db: Sess, cache: Cache, *, level1_code: str = "", level2_code: str = "", as_of: OptDate = None
) -> LevelOut:
    td, asof, env = await _envelope(db, cache, as_of)
    parent: ItemOut | None = None
    if not level1_code:
        out_lv, pkey = 1, None
    else:
        chain = await _resolve_chain(db, level1_code, level2_code)
        pnode = chain[-1]
        out_lv, pkey = len(chain) + 1, pnode["industry_code"]
        parent = await _node(db, pnode, len(chain), pnode["parent_code"], asof, td)
    rows = (await db.execute(_CHILDREN_SQL, {"p": pkey})).mappings().all()
    items = [await _node(db, dict(r), out_lv, pkey, asof, td) for r in rows]
    return LevelOut(**env, level=out_lv, parent=parent, items=items)


async def get_level_metrics(
    db: Sess,
    cache: Cache,
    *,
    level1_code: str,
    level2_code: str = "",
    level3_code: str = "",
    as_of: OptDate = None,
) -> QuoteOut:
    md = await market_day_service.resolve_latest_complete_day(db, cache=cache)
    td = as_of or (md.day if md else None)
    chain = await _resolve_chain(db, level1_code, level2_code, level3_code)
    node = chain[-1]
    item = await _node(db, node, len(chain), node["parent_code"], _scd2_query_day(as_of, td), td)
    assert item.metrics is not None
    return item.metrics


async def get_members(
    db: Sess,
    cache: Cache,
    *,
    level1_code: str,
    level2_code: str,
    level3_code: str,
    as_of: OptDate = None,
) -> MembersOut:
    td, asof, env = await _envelope(db, cache, as_of)
    l1, l2, l3 = await _resolve_chain(db, level1_code, level2_code, level3_code)
    has = (await db.execute(_EXISTS_SQL, {"scope_code": level3_code})).scalar()
    src = MEMBER_SOURCE_LEVEL if has else MEMBER_SOURCE_ROLLUP
    p = _member_params(
        asof=asof,
        trade_date=td,
        scope_code=level3_code,
        l1=level1_code,
        l2=level2_code,
        l3=level3_code,
    )
    cte = _EXACT_SQL if src == MEMBER_SOURCE_LEVEL else _ROLLUP_SQL
    m_sql = (
        f"WITH members AS ({cte}) SELECT m.symbol, m.stock_code, "
        "COALESCE(m.stock_name, st.name) AS name, m.node_code, m.effective_from, "
        "m.effective_to, q.open, q.high, q.low, q.close, q.pre_close, q.pct_chg, "
        "q.volume, q.amount * :amount_to_yuan AS amount, b.turnover_rate, b.volume_ratio "
        f"{_JOIN_SQL} ORDER BY m.symbol"
    )
    rows = (await db.execute(text(m_sql), p)).mappings().all()
    n1 = await _node(db, l1, 1, l1["parent_code"], asof, td)
    n2 = await _node(db, l2, 2, l2["parent_code"], asof, td)
    n3 = await _node(db, l3, 3, level2_code, asof, td, (src, p))
    assert n3.metrics is not None
    return MembersOut(
        **env,
        chain=[n1, n2, n3],
        metrics=n3.metrics,
        items=[assemble_member(dict(r)) for r in rows],
    )
