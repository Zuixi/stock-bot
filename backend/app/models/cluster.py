"""Clustering-related ORM models."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models import _types as t


class ClusteringRun(Base):
    __tablename__ = "clustering_runs"
    __table_args__ = t.tbl(
        "i:idx_clustering_runs_asof:asof_date i:idx_clustering_runs_created:created_at"
    )
    id: Mapped[t.UuidPK]
    name: Mapped[str | None]
    algorithm: Mapped[str] = mapped_column(nullable=False)
    params: Mapped[t.ReqJson]
    asof_date: Mapped[date] = mapped_column(nullable=False)
    window_days: Mapped[t.ReqInt]
    n_clusters: Mapped[int | None]
    silhouette: Mapped[t.Num8_4]
    metrics: Mapped[t.OptJson]
    status: Mapped[str] = mapped_column(default="completed")
    is_default: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[t.CreatedAt]
    members: Mapped[list[ClusteringMember]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    explanations: Mapped[list[ClusterExplanation]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class _RunChildBase(Base):
    __abstract__ = True
    id: Mapped[t.IntPK]
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clustering_runs.id", ondelete="CASCADE"), nullable=False
    )
    cluster_label: Mapped[t.ReqInt]
    created_at: Mapped[t.CreatedAt]


class ClusteringMember(_RunChildBase):
    __tablename__ = "clustering_members"
    __table_args__ = t.tbl(
        "u:uq_clustering_members:run_id,stock_id i:idx_clustering_members_run:run_id "
        "i:idx_clustering_members_stock:stock_id "
        "i:idx_clustering_members_label:run_id,cluster_label"
    )
    stock_id: Mapped[int] = t.fk("stocks.id")
    distance: Mapped[t.Num12_6]
    run: Mapped[ClusteringRun] = relationship(back_populates="members")


class ClusterExplanation(_RunChildBase):
    __tablename__ = "cluster_explanations"
    __table_args__ = t.tbl(
        "u:uq_cluster_explanation:run_id,cluster_label i:idx_cluster_explanations_run:run_id"
    )
    summary: Mapped[t.ReqText]
    input_summary: Mapped[t.OptText]
    model_version: Mapped[str | None]
    disclaimer: Mapped[t.OptText]
    run: Mapped[ClusteringRun] = relationship(back_populates="explanations")
