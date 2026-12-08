"""个股级跌停事实模型（`market_limit_down_stock_daily`）。

涨停侧（`MarketLimitUpStockDaily`）的镜像：把跌停方向的判定按交易日冻结成表，
供跌停/连续跌停/跌停打开的统计与回放使用。
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import BigInteger, Boolean, Date, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class MarketLimitDownStockDaily(Base):
    """个股级跌停/跌停打开/连续跌停事实（唯一键 `(trade_date, stock_id)`）。

    为什么落库：与涨停事实同因 —— 情绪聚合只剩数字，个股没有可追踪的对象；
    本表把跌停方向的判定（`is_dt`/`touched_down`/`is_open`/`prev_is_dt`/`streak`）
    按日冻结，读面不必每次回扫 `daily_quotes` + `stock_price_limits`。

    口径（不可动摇，与涨停侧逐条对齐）：
    - **判定列恒来自交易所限价**（`stock_price_limits.down_limit`）：
      `is_dt` = 收盘价 ≤ 跌停价（含容差）、`touched_down` = 最低价 ≤ 跌停价、
      `is_open` = 触板但收盘未封住（跌停打开）= `touched_down AND NOT is_dt`、
      `prev_is_dt` = 前一交易日是否跌停、`streak` = 截至 `trade_date` 的连续跌停天数。
      任何名称启发式（ST/代码前缀推限幅）都不得参与，名称是当前快照而非历史。
    - **缺失恒 NULL、绝不填 0**：0 是"没跌停 / 没触板 / 连跌 0 天"这一**事实断言**，
      "无法观测"（缺行情、缺限价）不得伪装成它。缺行本身即"缺失"的表达方式。
    - `streak` 恒为"截至 trade_date 的连续跌停数"：当日未收盘跌停即确定归零
      （0 是事实，不是缺失）。
    - `fact_source = "backfill"` 标记**回补可改写**的行：回补 upsert 的
      `DO UPDATE ... WHERE fact_source = 'backfill'` 只看已存储值，因此当天实时写下的
      `"local_calc"` 行对回补**完全不可见**——"实时行字节不变"是保证，不是巧合。
      反过来，`"local_calc"` 行永不被回补触碰，也永不被任何写入方重标。
    """

    __tablename__ = "market_limit_down_stock_daily"
    __table_args__ = (
        UniqueConstraint("trade_date", "stock_id", name="uq_limit_down_stock_daily_date_stock"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    stock_id: Mapped[int] = mapped_column(Integer, nullable=False)
    symbol: Mapped[str] = mapped_column(String(16), nullable=False)
    is_dt: Mapped[bool] = mapped_column(Boolean, nullable=False)  # 收盘跌停
    touched_down: Mapped[bool] = mapped_column(Boolean, nullable=False)  # 盘中触及跌停价
    # 跌停打开 = 触板但收盘未封住 = touched_down AND NOT is_dt
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False)
    prev_is_dt: Mapped[bool] = mapped_column(Boolean, nullable=False)  # 前一日是否跌停
    streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 连续跌停天数
    # 回补可改写标记；"local_calc" 行永不被回补触碰
    fact_source: Mapped[str] = mapped_column(String(16), nullable=False, default="local_calc")
