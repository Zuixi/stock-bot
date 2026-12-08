"""Financial statements and derived-metric ORM models."""

from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models import _types as t

_QUALITY_CHECK = t.ck(
    "chk_fin_quality_status",
    "quality_status IN ('reported', 'revised', 'derived', 'estimated', 'invalid')",
)


class FinancialRawRecord(Base):
    __tablename__ = "financial_raw_records"
    __table_args__ = t.tbl(
        "u:uq_financial_raw_record:source,dataset,source_record_key,payload_hash "
        "i:idx_financial_raw_source_dataset:source,dataset i:idx_financial_raw_stock:stock_id"
    )
    id: Mapped[t.IntPK]
    source: Mapped[t.Str64]
    dataset: Mapped[t.Str64]
    stock_id: Mapped[int | None] = mapped_column(nullable=True)
    ts_code: Mapped[t.OptStr24]
    request_params: Mapped[t.OptJson]
    source_record_key: Mapped[t.OptStr128]
    payload: Mapped[t.OptJson]
    payload_hash: Mapped[t.OptStr64]
    fetched_at: Mapped[t.DtTZ]
    created_at: Mapped[t.CreatedAt]


class _ReportMetaBase(Base):
    __abstract__ = True
    id: Mapped[t.IntPK]
    stock_id: Mapped[t.ReqInt]
    end_date: Mapped[t.DateCol]
    report_type: Mapped[str] = mapped_column(String(4), nullable=False)
    ann_date: Mapped[t.OptDate]
    f_ann_date: Mapped[t.OptDate]
    source: Mapped[t.Str64]
    update_flag: Mapped[t.OptStr8]
    as_of: Mapped[t.DtTZ]
    raw_record_id: Mapped[int | None] = mapped_column(nullable=True)


class FinancialReportVersion(_ReportMetaBase):
    __tablename__ = "financial_report_versions"
    __table_args__ = t.tbl(
        "u:uq_financial_report_version:stock_id,end_date,report_type,comp_type,source "
        "i:idx_financial_report_stock_date:stock_id,end_date "
        "i:idx_financial_report_ann_date:ann_date"
    )
    ts_code: Mapped[t.OptStr24]
    comp_type: Mapped[str] = t.sdef("1", 8)
    source_record_key: Mapped[t.OptStr128]
    currency: Mapped[str] = t.sdef("CNY", 8)
    quality_status: Mapped[str] = t.sdef("reported")
    created_at: Mapped[t.CreatedAt]


class FinancialReportRevision(_ReportMetaBase):
    __tablename__ = "financial_report_revisions"
    __table_args__ = t.tbl(
        "i:idx_fin_revision_version:report_version_id,superseded_at "
        "i:idx_fin_revision_stock_date:stock_id,end_date"
    )
    report_version_id: Mapped[int] = t.fk("financial_report_versions.id")
    comp_type: Mapped[t.Str8]
    quality_status: Mapped[t.Str16]
    superseded_at: Mapped[t.CreatedAt]


class _StatementFactsBase(Base):
    __abstract__ = True
    id: Mapped[t.IntPK]
    report_version_id: Mapped[int] = t.fk("financial_report_versions.id")


class IncomeStatementFacts(_StatementFactsBase):
    __tablename__ = "income_statement_facts"
    __table_args__ = t.tbl("u:uq_income_statement_facts_ver:report_version_id")
    revenue: Mapped[t.Num20_2]
    operate_cost: Mapped[t.Num20_2]
    operate_profit: Mapped[t.Num20_2]
    total_profit: Mapped[t.Num20_2]
    n_income: Mapped[t.Num20_2]
    n_income_attr_p: Mapped[t.Num20_2]
    deduct_n_income: Mapped[t.Num20_2]
    sell_exp: Mapped[t.Num20_2]
    admin_exp: Mapped[t.Num20_2]
    fin_exp: Mapped[t.Num20_2]
    rd_exp: Mapped[t.Num20_2]
    basic_eps: Mapped[t.Num16_6]
    diluted_eps: Mapped[t.Num16_6]


class BalanceSheetFacts(_StatementFactsBase):
    __tablename__ = "balance_sheet_facts"
    __table_args__ = t.tbl("u:uq_balance_sheet_facts_ver:report_version_id")
    total_assets: Mapped[t.Num20_2]
    total_liab: Mapped[t.Num20_2]
    total_hldr_eqy_exc_min_int: Mapped[t.Num20_2]
    total_hldr_eqy_inc_min_int: Mapped[t.Num20_2]
    money_cap: Mapped[t.Num20_2]
    accounts_receiv: Mapped[t.Num20_2]
    inventories: Mapped[t.Num20_2]
    fix_assets: Mapped[t.Num20_2]
    intan_assets: Mapped[t.Num20_2]
    st_borrow: Mapped[t.Num20_2]
    lt_borrow: Mapped[t.Num20_2]
    st_note_payable: Mapped[t.Num20_2]
    bond_payable: Mapped[t.Num20_2]


class CashFlowStatementFacts(_StatementFactsBase):
    __tablename__ = "cash_flow_statement_facts"
    __table_args__ = t.tbl("u:uq_cash_flow_statement_facts_ver:report_version_id")
    n_cashflow_act: Mapped[t.Num20_2]
    n_cashflow_inv_act: Mapped[t.Num20_2]
    n_cashflow_fin_act: Mapped[t.Num20_2]
    c_cash_equ_end_period: Mapped[t.Num20_2]
    c_paid_goods_s: Mapped[t.Num20_2]
    c_paid_to_for_empl: Mapped[t.Num20_2]
    c_paid_for_taxes: Mapped[t.Num20_2]
    c_recp_from_release_sale_sg: Mapped[t.Num20_2]


class FinancialMetric(Base):
    __tablename__ = "financial_metrics"
    __table_args__ = t.tbl(
        "u:uq_financial_metric_key:stock_id,report_version_id,metric_key "
        "i:idx_financial_metric_stock_key:stock_id,metric_key",
        _QUALITY_CHECK,
    )
    id: Mapped[t.IntPK]
    stock_id: Mapped[t.ReqInt]
    report_version_id: Mapped[int | None] = t.fk("financial_report_versions.id", null=True)
    metric_key: Mapped[t.Str64]
    value: Mapped[t.Num20_6]
    unit: Mapped[t.OptStr16]
    period_type: Mapped[t.OptStr16]
    calc_method: Mapped[str] = t.sdef("reported_by_provider", 32)
    source: Mapped[t.Str64]
    quality_status: Mapped[str] = t.sdef("reported")
    as_of: Mapped[t.DtTZ]
    created_at: Mapped[t.CreatedAt]
