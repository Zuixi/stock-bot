"""A股 7 榜的榜型抽象、PIT 财务选期与查询（S1.6）。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, cast

from sqlalchemy import TextClause, text

from app.schemas.ranking_board import (
    FinancialReportRefOut,
    RankingBoardCategory,
    RankingBoardItemOut,
    RankingBoardKey,
    RankingBoardResponseOut,
    RankingBoardSource,
    RankingCaliberOut,
)
from app.services import market_day_service
from app.services._market_common import Cache, Db, Row, Rows, kv, mappings, pick_attrs
from app.services._market_common import to_float as _to_float
from app.services.market_data_service import _today_sh
from app.services.market_service import _MARKET_CACHE_TTL, last_weekday

logger = logging.getLogger(__name__)
MOMENTUM_WINDOW_TRADING_DAYS, MOMENTUM_LOOKBACK_CALENDAR_DAYS = 20, 40
NEW_STOCK_CALENDAR_DAYS, _ST_NAME_PATTERN = 365, "ST"

MOMENTUM_CALIBER_TEMPLATE = (
    "股价月度{label}口径：{close_ref} 的复权收盘 ÷ 参考日复权收盘 − 1，"
    "其中参考日 = 口径交易日往前第 {window} 个交易日"
    "（日历回看上限 {lookback} 天内最近的一个交易日）；"
    "复权 = close × coalesce(adj_factor, 1)（前复权比值，免取基准日）。"
    "窗口内取不到参考日行情的标的（次新股 / 长期停牌）整只剔除，不进分子也不进分母。"
)
_SAMPLE_SCOPE_FULL = (
    "全市场：凡在该交易日有可用指标值的标的都参与排序，**含 ST、含次新股**"
    "（不做任何样本剔除；次新股/ST 逐行以 is_new_stock / is_st 标记，供前端筛选）。"
)
_SAMPLE_SCOPE_DIVIDEND = (
    "全市场：口径日 dv_ratio（股息率）**> 0** 的标的参与排序，**含 ST、含次新股**。"
    "dv_ratio 为 NULL 或 0 的标的**不进榜**（0 不是「股息率很低」，是「该指标无值」）；"
    "逐行标记 is_new_stock / is_st。"
)
_SAMPLE_SCOPE_MOMENTUM = (
    "全市场：在口径交易日与参考日**都有**复权收盘价的标的参与排序，**含 ST、含次新股**"
    "（窗口不足的整只剔除）；逐行标记 is_new_stock / is_st。"
)
_SAMPLE_SCOPE_FINANCIAL = (
    "全市场：在口径交易日**已有已公告财报**的标的参与排序，**含 ST、含次新股**。"
    "该交易日尚无任何已公告期的标的**不进榜**（不是排最后、更不是按 0 值排）；"
    "逐行标记 is_new_stock / is_st。"
)
_NO_FINANCIAL_CALIBER = "不适用（该榜不使用财务数据，只排序行情/估值指标）"

BasicSortParams = Literal["total_mv", "dv_ratio"]
FinancialColumn = Literal["n_income_attr_p", "roe"]
FinancialMetricKey = Literal["roe"]
FINANCIAL_COLUMN_SOURCE: dict[
    FinancialColumn, Literal["income_statement_facts", "financial_metrics"]
] = {
    "n_income_attr_p": "income_statement_facts",
    "roe": "financial_metrics",
}


@dataclass(frozen=True)
class RankingBoardSpec:
    key: RankingBoardKey
    label: str
    category: RankingBoardCategory
    source_kind: RankingBoardSource
    source_table: str
    sort_direction: Literal["DESC", "ASC"]
    metric_unit: str
    metric_key: str
    sample_scope: str
    basic_column: BasicSortParams | None = None
    financial_column: FinancialColumn | None = None
    financial_metric_key: FinancialMetricKey | None = None
    extra_notes: tuple[str, ...] = ()


_REF_DAY_CTE = (
    "WITH ref_day AS (SELECT max(trade_date) AS day FROM daily_quotes "
    "WHERE trade_date < :as_of "
    "AND trade_date >= CAST(:as_of AS date) - CAST(:lookback_days AS integer) "
    "AND trade_date <= CAST(:as_of AS date) - make_interval(days => :window_days)) "
)
_PIT_CTE = (
    "WITH ann AS (SELECT v.id, v.stock_id, v.end_date, v.report_type, "
    "coalesce(v.f_ann_date, v.ann_date) AS ann_date, "
    "CASE WHEN v.f_ann_date IS NOT NULL THEN 'f_ann_date' ELSE 'ann_date' END AS ann_date_source "
    "FROM financial_report_versions v WHERE v.comp_type = '1' "
    "AND coalesce(v.f_ann_date, v.ann_date) IS NOT NULL "
    "AND coalesce(v.f_ann_date, v.ann_date) <= CAST(:as_of AS date)), "
    "have AS (SELECT DISTINCT ON (a.stock_id) a.stock_id, a.id AS report_version_id, "
    "a.end_date, a.report_type, a.ann_date, a.ann_date_source "
    "FROM ann a {vj} ORDER BY a.stock_id, a.end_date DESC, a.ann_date DESC) "
)


def _financial_value_sql(col: FinancialColumn) -> str:
    return f"im.{col}" if FINANCIAL_COLUMN_SOURCE[col] == "income_statement_facts" else "im.value"


def _fin_join(col: FinancialColumn, alias: str, on_col: str, with_nn: bool = False) -> str:
    if FINANCIAL_COLUMN_SOURCE[col] == "income_statement_facts":
        nn = f" AND {alias}.{col} IS NOT NULL" if with_nn else ""
        return f"JOIN income_statement_facts {alias} ON {alias}.report_version_id = {on_col}{nn}"
    nn = f" AND {alias}.value IS NOT NULL" if with_nn else ""
    return (
        f"JOIN financial_metrics {alias} ON {alias}.report_version_id = {on_col}"
        f" AND {alias}.metric_key = :metric_key{nn}"
    )


def _financial_pit_cte(col: FinancialColumn) -> str:
    return _PIT_CTE.format(vj=_fin_join(col, "fm", "a.id", with_nn=True))


_BASIC_W: dict[BasicSortParams, str] = {
    "total_mv": "b.trade_date = :as_of AND b.total_mv IS NOT NULL",
    "dv_ratio": "b.trade_date = :as_of AND b.dv_ratio IS NOT NULL AND b.dv_ratio > 0",
}
_MOM_KEYS: tuple[tuple[Literal["monthly_gain", "monthly_loss"], str], ...] = (
    ("monthly_gain", "DESC"),
    ("monthly_loss", "ASC"),
)
_FIN_COLS: tuple[FinancialColumn, ...] = ("n_income_attr_p", "roe")
BASIC_SQL: dict[BasicSortParams, TextClause] = {
    c: text(
        f"SELECT s.symbol, s.name, s.exchange, b.close, b.{c} AS metric, b.total_mv, b.dv_ratio, "
        f"s.list_date FROM daily_basic_indicators b JOIN stocks s ON s.id = b.stock_id "
        f"WHERE {w} ORDER BY b.{c} DESC, b.stock_id ASC LIMIT :extra_rows"
    )
    for c, w in _BASIC_W.items()
}
BASIC_COUNT_SQL: dict[BasicSortParams, TextClause] = {
    c: text(f"SELECT count(*) AS stock_count FROM daily_basic_indicators b WHERE {w}")
    for c, w in _BASIC_W.items()
}
MOMENTUM_SQL: dict[Literal["monthly_gain", "monthly_loss"], TextClause] = {
    k: text(
        f"{_REF_DAY_CTE}SELECT s.symbol, s.name, s.exchange, cur.close, cur.pct_chg, "
        "(cur.close * coalesce(cur.adj_factor, 1) / (ref.close * coalesce(ref.adj_factor, 1)) - 1)"
        " * 100 AS metric, b.total_mv, b.dv_ratio, s.list_date FROM daily_quotes cur "
        "JOIN stocks s ON s.id = cur.stock_id JOIN ref_day ON ref_day.day IS NOT NULL "
        "JOIN daily_quotes ref ON ref.stock_id = cur.stock_id AND ref.trade_date = ref_day.day "
        "LEFT JOIN daily_basic_indicators b ON b.stock_id = cur.stock_id AND b.trade_date = :as_of "
        "WHERE cur.trade_date = :as_of AND cur.close IS NOT NULL AND cur.close > 0 "
        f"AND ref.close IS NOT NULL AND ref.close > 0 ORDER BY metric {d}, cur.stock_id ASC "
        "LIMIT :limit OFFSET :offset"
    )
    for k, d in _MOM_KEYS
}
MOMENTUM_COUNT_SQL = text(
    f"{_REF_DAY_CTE}SELECT count(*) AS stock_count FROM daily_quotes cur "
    "JOIN ref_day ON ref_day.day IS NOT NULL "
    "JOIN daily_quotes ref ON ref.stock_id = cur.stock_id AND ref.trade_date = ref_day.day "
    "WHERE cur.trade_date = :as_of AND cur.close IS NOT NULL AND cur.close > 0 "
    "AND ref.close IS NOT NULL AND ref.close > 0"
)
FINANCIAL_SQL: dict[FinancialColumn, TextClause] = {
    c: text(
        f"{_financial_pit_cte(c)}SELECT s.symbol, s.name, s.exchange, q.close, q.pct_chg, "
        f"{_financial_value_sql(c)} AS metric, b.total_mv, b.dv_ratio, s.list_date, "
        "h.end_date, h.report_type, h.ann_date, h.ann_date_source "
        f"FROM have h {_fin_join(c, 'im', 'h.report_version_id')} "
        "JOIN stocks s ON s.id = h.stock_id "
        "LEFT JOIN daily_quotes q ON q.stock_id = h.stock_id AND q.trade_date = :as_of "
        "LEFT JOIN daily_basic_indicators b ON b.stock_id = h.stock_id AND b.trade_date = :as_of "
        f"WHERE {_financial_value_sql(c)} IS NOT NULL "
        f"ORDER BY {_financial_value_sql(c)} DESC, h.stock_id ASC LIMIT :limit OFFSET :offset"
    )
    for c in _FIN_COLS
}
FINANCIAL_STATS_SQL: dict[FinancialColumn, TextClause] = {
    c: text(
        f"{_financial_pit_cte(c)}SELECT h.end_date, h.report_type, {cnt} AS stock_count "
        f"FROM have h {_fin_join(c, 'im', 'h.report_version_id')} {extra}"
        f"WHERE {_financial_value_sql(c)} IS NOT NULL "
        "GROUP BY h.end_date, h.report_type ORDER BY h.end_date DESC, h.report_type"
    )
    for c in _FIN_COLS
    for cnt, extra in (
        ("count(DISTINCT h.stock_id)", "")
        if FINANCIAL_COLUMN_SOURCE[c] == "financial_metrics"
        else ("count(DISTINCT s.id)", "JOIN stocks s ON s.id = h.stock_id "),
    )
}
_ALL_HAVE_SQL = text(
    "SELECT count(DISTINCT v.stock_id) AS stock_count FROM financial_report_versions v "
    "WHERE v.comp_type = '1' AND coalesce(v.f_ann_date, v.ann_date) IS NOT NULL "
    "AND coalesce(v.f_ann_date, v.ann_date) <= CAST(:as_of AS date)"
)

_N_DV = ("dv_ratio = 0 的标的**不进榜**（0 表示该指标无值，不是「股息率极低」）。",)
_N_H1 = (
    "「半年利润」排序不把报告期钉在 06-30：取该交易日已公告的最新一期归母净利润，"
    "故榜上可能同时出现中报与一季报（逐行给出报告期）。",
)
_N_FY = (
    "TuShare 的 ``income`` 只有累计口径（``report_type`` = 1 合并报表），"
    "单季值需另算；本榜按已公告最新一期的**累计**归母净利润排序。",
)
_N_ROE = ("ROE 为 TuShare ``fina_indicator.roe`` 原样值（已公告口径），非本地重算。",)
_RAW_BOARDS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "market_cap|市值|valuation|daily_basic|DESC|万元|total_mv",
        "daily_basic_indicators.total_mv",
        (),
    ),
    (
        "dividend_yield|股息率|valuation|daily_basic|DESC|%|dv_ratio",
        "daily_basic_indicators.dv_ratio",
        _N_DV,
    ),
    (
        "monthly_gain|股价月度涨幅|price|daily_quotes_window|DESC|%|monthly_pct_chg",
        "daily_quotes（窗口聚合）",
        (),
    ),
    (
        "monthly_loss|股价月度跌幅|price|daily_quotes_window|ASC|%|monthly_pct_chg",
        "daily_quotes（窗口聚合）",
        (),
    ),
    (
        "half_year_profit|半年利润|financial|financial_statement|DESC|元|n_income_attr_p",
        "income_statement_facts.n_income_attr_p",
        _N_H1,
    ),
    (
        "annual_profit|年利润|financial|financial_statement|DESC|元|n_income_attr_p",
        "income_statement_facts.n_income_attr_p",
        _N_FY,
    ),
    ("roe|ROE|financial|financial_statement|DESC|%|roe", "financial_metrics.roe", _N_ROE),
)


def _mk_spec(meta: str, tbl: str, notes: tuple[str, ...]) -> RankingBoardSpec:
    k, lbl, cat, sk, sd, unit, mk = meta.split("|")
    sc = (
        _SAMPLE_SCOPE_FULL
        if k == "market_cap"
        else (_SAMPLE_SCOPE_FINANCIAL if cat == "financial" else "")
    )
    bc, fc = (mk if sk == "daily_basic" else None), (mk if sk == "financial_statement" else None)
    fmk: Any = "roe" if fc else None
    a: Any = (k, lbl, cat, sk, tbl, sd, unit, mk, sc, bc, fc, fmk, notes)
    return RankingBoardSpec(*a)


_BOARD_SPECS = tuple(_mk_spec(m, t, n) for m, t, n in _RAW_BOARDS)
BOARDS: dict[RankingBoardKey, RankingBoardSpec] = {s.key: s for s in _BOARD_SPECS}
BOARD_ORDER: tuple[RankingBoardKey, ...] = tuple(BOARDS)
_REPORT_LABELS = {"FY": "年报", "H1": "中报", "Q1": "一季报", "Q3": "三季报"}


def get_board(key: str) -> RankingBoardSpec:
    if (spec := BOARDS.get(cast(RankingBoardKey, key))) is None:
        raise ValueError(f"unknown ranking board: {key}")
    return spec


def _row_to_item(
    spec: RankingBoardSpec, row: Row, *, rank: int, as_of: date
) -> RankingBoardItemOut:
    name, ld, m = row.get("name"), row.get("list_date"), _to_float(row.get("metric"))
    is_st = bool(name) and _ST_NAME_PATTERN in cast(str, name).upper()
    is_new = ld is not None and (as_of - ld).days < NEW_STOCK_CALENDAR_DAYS
    flts = {k: _to_float(row.get(k)) for k in ("close", "pct_chg", "total_mv", "dv_ratio")}
    p = kv(
        "rank symbol name exchange is_st is_new_stock",
        (rank, row["symbol"], row["name"], row.get("exchange"), is_st, is_new),
        **flts,
    )
    if spec.source_kind == "daily_basic" and spec.basic_column in ("total_mv", "dv_ratio"):
        p[spec.basic_column] = m
    elif spec.source_kind == "daily_quotes_window":
        p["monthly_pct_chg"] = m
    elif spec.source_kind == "financial_statement":
        p["n_income_attr_p" if spec.financial_column == "n_income_attr_p" else "roe"] = m
        if (ed := row.get("end_date")) is not None:
            rt, src = str(row.get("report_type")), str(row["ann_date_source"])
            p["financial_report"] = FinancialReportRefOut(
                end_date=ed, report_type=rt, ann_date=row["ann_date"], ann_date_source=src
            )
    return RankingBoardItemOut(**p)


def _caliber(
    spec: RankingBoardSpec, as_of: date, period_mix: list[tuple[str, str, int]]
) -> RankingCaliberOut:
    if spec.source_kind == "financial_statement":
        head = (
            f"{spec.label}取「口径交易日**已公告**的最新一期」财报，不是「库里最新一期」："
            "可见性判据 ann_date = coalesce(f_ann_date, ann_date) ≤ 口径交易日"
            "（公告日 ≤ 该交易日的报表才算当时可得），其中 f_ann_date = 实际公告日优先、"
            "缺失才回退 ann_date，逐行以 ann_date_source 标注。"
            "取期末排序 (end_date DESC, ann_date DESC)，"
            "逐行给出实际取到的报告期与公告日。口径提示：不限报告期类型（中报/年报/季报都算「一期」）。"
        )
        dist = "；".join(f"{lbl}（{e}）{c} 只" for e, lbl, c in period_mix)
        tail = (
            f"本榜实际取到的报告期分布：{dist}。"
            if period_mix
            else "本榜当前取到的报告期分布：无（该交易日没有任何标的已公告财报）。"
        )
        return RankingCaliberOut(
            trade_date=as_of, financial_period=head + tail, sample_scope=spec.sample_scope
        )
    if spec.source_kind == "daily_quotes_window":
        fp = MOMENTUM_CALIBER_TEMPLATE.format(
            label="涨幅" if spec.sort_direction == "DESC" else "跌幅",
            close_ref="口径交易日",
            window=MOMENTUM_WINDOW_TRADING_DAYS,
            lookback=MOMENTUM_LOOKBACK_CALENDAR_DAYS,
        )
        return RankingCaliberOut(
            trade_date=as_of, financial_period=fp, sample_scope=_SAMPLE_SCOPE_MOMENTUM
        )
    scope = _SAMPLE_SCOPE_DIVIDEND if spec.basic_column == "dv_ratio" else spec.sample_scope
    return RankingCaliberOut(
        trade_date=as_of, financial_period=_NO_FINANCIAL_CALIBER, sample_scope=scope
    )


def _notes(
    spec: RankingBoardSpec,
    *,
    returned_rows: int,
    limit: int,
    eligible_rows: int,
    truncated_ties: bool,
    all_have_financials: int | None,
) -> list[str]:
    notes = list(spec.extra_notes)
    if returned_rows < limit:
        if spec.source_kind == "financial_statement":
            det = (
                f"该交易日已公告财报的标的有 {all_have_financials} 只，"
                f"其中 {spec.metric_key} 有值（非 NULL）的才计入分母并可参与排序"
                if all_have_financials is not None
                else f"分母与排序同一判据：{spec.metric_key} 有值的标的才计入"
            )
            notes.append(
                f"不足 {limit} 条：本榜实际返回 {returned_rows} 条，"
                f"口径下可参与排序的标的仅 {eligible_rows} 只（{det}）。"
            )
        else:
            notes.append(
                f"不足 {limit} 条：本榜实际返回 {returned_rows} 条，"
                f"口径下可参与排序的标的仅 {eligible_rows} 只（口径见 caliber.sample_scope）。"
            )
    if truncated_ties:
        notes.append(
            f"第 {limit} 名存在并列：第 {limit + 1} 名的 {spec.metric_key} 与第 {limit} 名相同，"
            f"榜尾是按 stock_id 升序切出来的，不是唯一前 {limit} 名。"
        )
    return notes


async def _fetch_rows(
    db: Db, spec: RankingBoardSpec, *, as_of: date, limit: int, offset: int
) -> Rows:
    params: Row = {"as_of": as_of, "limit": limit, "offset": offset}
    if spec.source_kind == "daily_basic":
        assert spec.basic_column is not None
        stmt, params = BASIC_SQL[spec.basic_column], {"as_of": as_of, "extra_rows": limit + 1}
    elif spec.source_kind == "daily_quotes_window":
        stmt = MOMENTUM_SQL[cast(Any, spec.key)]
        params.update(
            window_days=MOMENTUM_WINDOW_TRADING_DAYS, lookback_days=MOMENTUM_LOOKBACK_CALENDAR_DAYS
        )
    else:
        assert spec.financial_column is not None
        stmt, params["metric_key"] = FINANCIAL_SQL[spec.financial_column], spec.financial_metric_key
    return await mappings(db, stmt, params)


async def _eligible_rows(
    db: Db, spec: RankingBoardSpec, as_of: date
) -> tuple[int, list[tuple[str, str, int]]]:
    if spec.source_kind == "daily_basic":
        assert spec.basic_column is not None
        res = await db.execute(BASIC_COUNT_SQL[spec.basic_column], {"as_of": as_of})
        return int(res.mappings().one()["stock_count"]), []
    if spec.source_kind == "daily_quotes_window":
        p = {
            "as_of": as_of,
            "window_days": MOMENTUM_WINDOW_TRADING_DAYS,
            "lookback_days": MOMENTUM_LOOKBACK_CALENDAR_DAYS,
        }
        return int((await db.execute(MOMENTUM_COUNT_SQL, p)).mappings().one()["stock_count"]), []
    assert spec.financial_column is not None
    p = {"as_of": as_of, "metric_key": spec.financial_metric_key}
    rows = await mappings(db, FINANCIAL_STATS_SQL[spec.financial_column], p)
    lbl = _REPORT_LABELS
    mix = [
        (r["end_date"].isoformat(), lbl.get(t := str(r["report_type"]), t), int(r["stock_count"]))
        for r in rows
    ]
    return sum(c for _, _, c in mix), mix


async def _all_have_financials(db: Db, as_of: date) -> int:
    return int((await db.execute(_ALL_HAVE_SQL, {"as_of": as_of})).mappings().one()["stock_count"])


_RESP_K = (
    "as_of as_of_quality as_of_reason is_latest_trading_day returned_rows "
    "eligible_rows truncated_ties notes caliber items"
)


async def get_ranking_board(
    db: Db, cache: Cache, board_key: str, limit: int = 100
) -> RankingBoardResponseOut:
    spec = get_board(board_key)
    md = await market_day_service.resolve_latest_complete_day(db, cache=cache)
    ks = ("key", "label", "category", "sort_direction", "metric_unit")
    base = pick_attrs(spec, ks, source=spec.source_kind, limit=limit)
    if md is None:
        as_of = last_weekday(_today_sh())
        msg = f"不足 {limit} 条：本榜实际返回 0 条 —— 行情库当前没有任何完整交易日。"
        a0 = (as_of, "partial", None, False, 0, 0)
        b0: tuple[Any, ...] = (False, [msg], _caliber(spec, as_of, []), [])
        return RankingBoardResponseOut(**base, **kv(_RESP_K, (*a0, *b0)))

    ck = f"market:ranking-board:{spec.key}:{limit}:{md.day.isoformat()}"
    if cache and isinstance(hit := await cache.get(ck), dict):
        return RankingBoardResponseOut.model_validate(
            {**hit, "as_of_quality": hit.get("as_of_quality", "partial")}
        )

    fetched = await _fetch_rows(db, spec, as_of=md.day, limit=limit, offset=0)
    rows = fetched[:limit]
    ties = len(fetched) > limit and _to_float(fetched[limit].get("metric")) == _to_float(
        fetched[limit - 1].get("metric")
    )
    elig, mix = await _eligible_rows(db, spec, md.day)
    all_h = (
        await _all_have_financials(db, md.day)
        if spec.source_kind == "financial_statement" and len(rows) < limit
        else None
    )
    notes = _notes(
        spec,
        returned_rows=len(rows),
        limit=limit,
        eligible_rows=elig,
        truncated_ties=ties,
        all_have_financials=all_h,
    )
    items = [_row_to_item(spec, r, rank=i + 1, as_of=md.day) for i, r in enumerate(rows)]
    a1 = (md.day, md.quality, md.reason, md.day == last_weekday(_today_sh()), len(rows), elig)
    out = RankingBoardResponseOut(
        **base, **kv(_RESP_K, (*a1, ties, notes, _caliber(spec, md.day, mix), items))
    )
    if cache:
        await cache.set(ck, out.model_dump(mode="json"), _MARKET_CACHE_TTL)
    return out


def board_catalog() -> list[tuple[str, str, str]]:
    return [(k, BOARDS[k].label, BOARDS[k].category) for k in BOARD_ORDER]


__all__ = [
    "BOARDS",
    "BOARD_ORDER",
    "MOMENTUM_WINDOW_TRADING_DAYS",
    "MOMENTUM_LOOKBACK_CALENDAR_DAYS",
    "NEW_STOCK_CALENDAR_DAYS",
    "RankingBoardSpec",
    "board_catalog",
    "get_board",
    "get_ranking_board",
]
