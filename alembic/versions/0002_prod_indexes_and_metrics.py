"""Add production indexes, Postgres FTS GIN index, skill_daily_metrics, and pipeline_runs.

Revision ID: 0002_prod_indexes_metrics
Revises: 0001_initial
Create Date: 2026-12-24
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0002_prod_indexes_metrics"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def _column_names(inspector: sa.Inspector, table: str) -> set[str]:
    if table not in inspector.get_table_names():
        return set()
    return {col["name"] for col in inspector.get_columns(table)}


def _index_names(inspector: sa.Inspector, table: str) -> set[str]:
    if table not in inspector.get_table_names():
        return set()
    return {idx["name"] for idx in inspector.get_indexes(table) if idx.get("name")}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    dialect = bind.dialect.name
    tables = set(inspector.get_table_names())

    # 1. job_snapshots upgrades
    if "job_snapshots" in tables:
        job_cols = _column_names(inspector, "job_snapshots")
        if "is_tech_role" not in job_cols:
            op.add_column(
                "job_snapshots",
                sa.Column("is_tech_role", sa.Boolean(), nullable=False, server_default=sa.true()),
            )
        job_indexes = _index_names(inspector, "job_snapshots")
        if "idx_job_snapshots_date" not in job_indexes:
            op.create_index("idx_job_snapshots_date", "job_snapshots", ["snapshot_date"])
        if "idx_job_snapshots_source" not in job_indexes:
            op.create_index("idx_job_snapshots_source", "job_snapshots", ["source"])
        if dialect == "postgresql":
            pk = inspector.get_pk_constraint("job_snapshots")
            if not pk or not pk.get("constrained_columns"):
                op.create_primary_key("pk_job_snapshots", "job_snapshots", ["id", "snapshot_date"])
            op.execute(
                sa.text(
                    "CREATE INDEX IF NOT EXISTS idx_job_snapshots_fts ON job_snapshots "
                    "USING GIN (to_tsvector('english', "
                    "coalesce(title, '') || ' ' || coalesce(company, '') || ' ' || "
                    "coalesce(tags, '') || ' ' || coalesce(description, '')))"
                )
            )

    # 2. skill_trends upgrades
    if "skill_trends" in tables:
        trend_cols = _column_names(inspector, "skill_trends")
        additions = [
            (
                "slope_per_day",
                sa.Column(
                    "slope_per_day", sa.Float(), nullable=False, server_default=sa.text("0.0")
                ),
            ),
            (
                "sample_size",
                sa.Column("sample_size", sa.Integer(), nullable=False, server_default=sa.text("0")),
            ),
            (
                "window_days",
                sa.Column(
                    "window_days", sa.Integer(), nullable=False, server_default=sa.text("30")
                ),
            ),
            (
                "contains_simulated",
                sa.Column(
                    "contains_simulated",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            ),
            (
                "low_sample_warning",
                sa.Column(
                    "low_sample_warning",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                ),
            ),
        ]
        for col_name, col_def in additions:
            if col_name not in trend_cols:
                op.add_column("skill_trends", col_def)

    # 3. skill_daily_metrics table
    if "skill_daily_metrics" not in tables:
        op.create_table(
            "skill_daily_metrics",
            sa.Column("skill", sa.String(100), nullable=False),
            sa.Column("snapshot_date", sa.Date(), nullable=False),
            sa.Column("mention_count", sa.Integer(), nullable=False),
            sa.Column("total_jobs", sa.Integer(), nullable=False),
            sa.Column("demand_pct", sa.Float(), nullable=False),
            sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.PrimaryKeyConstraint("skill", "snapshot_date", name="pk_skill_daily_metrics"),
        )
        op.create_index("idx_skill_daily_metrics_date", "skill_daily_metrics", ["snapshot_date"])

    # 4. pipeline_runs table
    if "pipeline_runs" not in tables:
        op.create_table(
            "pipeline_runs",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("stage", sa.String(40), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column(
                "started_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("jobs_fetched", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("jobs_inserted", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("skills_computed", sa.Integer(), nullable=False, server_default=sa.text("0")),
            sa.Column("error_message", sa.Text(), nullable=True),
        )
        op.create_index(
            "idx_pipeline_runs_stage_started",
            "pipeline_runs",
            ["stage", "started_at"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    op.drop_table("pipeline_runs")
    op.drop_table("skill_daily_metrics")
    if dialect == "postgresql":
        op.execute(sa.text("DROP INDEX IF EXISTS idx_job_snapshots_fts"))
    op.drop_index("idx_job_snapshots_source", table_name="job_snapshots")
    op.drop_index("idx_job_snapshots_date", table_name="job_snapshots")
