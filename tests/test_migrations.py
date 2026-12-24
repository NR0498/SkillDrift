import importlib
from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command


def test_alembic_upgrade_head_on_sqlite(tmp_path):
    db_file = tmp_path / "alembic_test.db"
    alembic_ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")

    command.upgrade(cfg, "head")

    engine = create_engine(f"sqlite:///{db_file}")
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"job_snapshots", "skill_trends", "skill_daily_metrics", "pipeline_runs"} <= tables

    job_cols = {c["name"] for c in inspector.get_columns("job_snapshots")}
    assert {"is_tech_role", "location", "is_remote"} <= job_cols
    job_indexes = {idx["name"] for idx in inspector.get_indexes("job_snapshots")}
    assert {
        "idx_job_snapshots_date",
        "idx_job_snapshots_source",
        "idx_job_snapshots_location",
    } <= job_indexes

    trend_cols = {c["name"] for c in inspector.get_columns("skill_trends")}
    assert {
        "slope_per_day",
        "sample_size",
        "window_days",
        "contains_simulated",
        "low_sample_warning",
    } <= trend_cols
    engine.dispose()


def test_migrate_to_neon_imports_without_side_effects():
    module = importlib.import_module("migrate_to_neon")
    assert hasattr(module, "main")
    assert hasattr(module, "migrate_jobs")
    assert hasattr(module, "migrate_trends")
