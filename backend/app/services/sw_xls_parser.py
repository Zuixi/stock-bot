"""申万行业分类 XLS/XLSX 本地文件解析器。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TypedDict

logger = logging.getLogger(__name__)


class SwClassRow(TypedDict):
    industry_code: str
    level: int
    industry_name: str
    parent_code: str | None


class SwMemberRow(TypedDict):
    industry_code: str
    stock_code: str
    symbol: str
    stock_name: str


def parse_sw_classes(filepath: str | Path) -> list[SwClassRow]:
    """解析 SwClassCode_2021.xls 为扁平三级分类节点列表。"""
    import xlrd  # noqa: PLC0415

    ws = xlrd.open_workbook(str(filepath)).sheet_by_index(0)
    out: list[SwClassRow] = []
    for i in range(1, ws.nrows):
        code, l1, l2, l3 = (str(ws.cell_value(i, c)).strip() for c in range(4))
        if not code:
            continue
        lv, nm, par = (
            (3, l3, code[:4] + "00")
            if l3
            else ((2, l2, code[:2] + "0000") if l2 else (1, l1, None))
        )
        out.append(SwClassRow(industry_code=code, level=lv, industry_name=nm, parent_code=par))
    c1, c2, c3 = (sum(r["level"] == lv for r in out) for lv in (1, 2, 3))
    logger.info("Parsed %d SW classification nodes (L1=%d, L2=%d, L3=%d)", len(out), c1, c2, c3)
    return out


def parse_sw_members(filepath: str | Path) -> list[SwMemberRow]:
    """解析最新个股行业分类.xlsx 中的 A 股成分映射。"""
    import openpyxl  # noqa: PLC0415

    wb = openpyxl.load_workbook(str(filepath), read_only=True, data_only=True)
    out: list[SwMemberRow] = []
    for row in wb.active.iter_rows(min_row=2, values_only=True):
        if (str(row[0]).strip() if row[0] else "") != "A股":
            continue
        ic, sc = (str(row[1]).strip() if row[1] else ""), (str(row[2]).strip() if row[2] else "")
        if ic and sc:
            nm = str(row[3]).strip() if row[3] else ""
            out.append(
                SwMemberRow(industry_code=ic, stock_code=sc, symbol=sc.split(".")[0], stock_name=nm)
            )
    wb.close()
    logger.info("Parsed %d A-share SW industry member mappings", len(out))
    return out
