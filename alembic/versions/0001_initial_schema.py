"""Initial job_snapshots and skill_trends schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-24
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "job_snapshots" not in existing:
        op.create_table(
            "job_snapshots",
            sa.Column("id", sa.String(64), nullable=False),
            sa.Column("title", sa.Text(), nullable=False),
            sa.Column("company", sa.Text(), nullable=False),
            sa.Column("tags", sa.Text(), nullable=False, server_default=""),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("snapshot_date", sa.Date(), nullable=False),
            sa.Column("source", sa.String(64), nullable=False),
            sa.Column("source_url", sa.Text(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.PrimaryKeyConstraint("id", "snapshot_date", name="pk_job_snapshots"),
        )

    if "skill_trends" not in existing:
        op.create_table(
            "skill_trends",
            sa.Column("skill", sa.String(100), primary_key=True),
            sa.Column("drift", sa.Float(), nullable=False),
            sa.Column("current_pct", sa.Float(), nullable=False),
            sa.Column("snapshots", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("trend_json", sa.Text(), nullable=False),
            sa.Column(
                "computed_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )


def downgrade() -> None:
    op.drop_table("skill_trends")
    op.drop_table("job_snapshots")
