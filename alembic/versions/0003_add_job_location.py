"""Add location and is_remote columns to job_snapshots for location-aware job filtering.

Revision ID: 0003_add_job_location
Revises: 0002_prod_indexes_metrics
Create Date: 2026-12-24
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0003_add_job_location"
down_revision = "0002_prod_indexes_metrics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "job_snapshots" not in inspector.get_table_names():
        return

    cols = {col["name"] for col in inspector.get_columns("job_snapshots")}
    if "location" not in cols:
        op.add_column(
            "job_snapshots",
            sa.Column("location", sa.Text(), nullable=False, server_default=sa.text("''")),
        )
    if "is_remote" not in cols:
        op.add_column(
            "job_snapshots",
            sa.Column("is_remote", sa.Boolean(), nullable=False, server_default=sa.true()),
        )

    indexes = {idx["name"] for idx in inspector.get_indexes("job_snapshots") if idx.get("name")}
    if "idx_job_snapshots_location" not in indexes:
        op.create_index("idx_job_snapshots_location", "job_snapshots", ["location"])


def downgrade() -> None:
    op.drop_index("idx_job_snapshots_location", table_name="job_snapshots")
    op.drop_column("job_snapshots", "is_remote")
    op.drop_column("job_snapshots", "location")
