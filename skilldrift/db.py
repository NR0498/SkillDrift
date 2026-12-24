from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    create_engine,
    false,
    func,
    text,
    true,
)
from sqlalchemy.engine import URL, Connection, Engine
from sqlalchemy.pool import NullPool

from skilldrift.config import Settings, get_settings

metadata = MetaData()

job_snapshots = Table(
    "job_snapshots",
    metadata,
    Column("id", String(64), nullable=False),
    Column("title", Text, nullable=False),
    Column("company", Text, nullable=False),
    Column("tags", Text, nullable=False, default=""),
    Column("description", Text, nullable=False, default=""),
    Column("snapshot_date", Date, nullable=False),
    Column("source", String(64), nullable=False),
    Column("source_url", Text, nullable=True),
    Column("location", Text, nullable=False, server_default=text("''")),
    Column("is_remote", Boolean, nullable=False, server_default=true()),
    Column("is_tech_role", Boolean, nullable=False, server_default=true()),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    PrimaryKeyConstraint("id", "snapshot_date", name="pk_job_snapshots"),
    Index("idx_job_snapshots_date", "snapshot_date"),
    Index("idx_job_snapshots_source", "source"),
    Index("idx_job_snapshots_location", "location"),
)

skill_trends = Table(
    "skill_trends",
    metadata,
    Column("skill", String(100), primary_key=True),
    Column("drift", Float, nullable=False),
    Column("slope_per_day", Float, nullable=False, server_default=text("0.0")),
    Column("current_pct", Float, nullable=False),
    Column("snapshots", Integer, nullable=False),
    Column("sample_size", Integer, nullable=False, server_default=text("0")),
    Column("window_days", Integer, nullable=False, server_default=text("30")),
    Column("contains_simulated", Boolean, nullable=False, server_default=false()),
    Column("low_sample_warning", Boolean, nullable=False, server_default=false()),
    Column("status", String(20), nullable=False),
    Column("trend_json", Text, nullable=False),
    Column("computed_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
)

skill_daily_metrics = Table(
    "skill_daily_metrics",
    metadata,
    Column("skill", String(100), nullable=False),
    Column("snapshot_date", Date, nullable=False),
    Column("mention_count", Integer, nullable=False),
    Column("total_jobs", Integer, nullable=False),
    Column("demand_pct", Float, nullable=False),
    Column("is_simulated", Boolean, nullable=False, server_default=false()),
    PrimaryKeyConstraint("skill", "snapshot_date", name="pk_skill_daily_metrics"),
    Index("idx_skill_daily_metrics_date", "snapshot_date"),
)

pipeline_runs = Table(
    "pipeline_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("stage", String(40), nullable=False),
    Column("status", String(20), nullable=False),
    Column("started_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    Column("jobs_fetched", Integer, nullable=False, server_default=text("0")),
    Column("jobs_inserted", Integer, nullable=False, server_default=text("0")),
    Column("skills_computed", Integer, nullable=False, server_default=text("0")),
    Column("error_message", Text, nullable=True),
    Index("idx_pipeline_runs_stage_started", "stage", "started_at"),
)

_ENGINE_CACHE: dict[tuple[str, bool], Engine] = {}
_ENGINE_LOCK = threading.Lock()


def _sqlite_url(path: Path) -> URL:
    return URL.create("sqlite", database=str(path.resolve()))


def _cache_key(url: str | URL) -> tuple[str, bool]:
    if isinstance(url, URL):
        rendered = url.render_as_string(hide_password=False)
    else:
        rendered = str(url)
    return (rendered, bool(os.getenv("VERCEL")))


def create_db_engine(url: str | URL) -> Engine:
    url_str = url.render_as_string(hide_password=False) if isinstance(url, URL) else str(url)
    kwargs: dict = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }
    if url_str.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    elif url_str.startswith(("postgresql://", "postgresql+psycopg://")):
        kwargs["connect_args"] = {"connect_timeout": 10}
        if os.getenv("VERCEL"):
            # Serverless functions rely on Neon PgBouncer pooling rather than local pools.
            kwargs["poolclass"] = NullPool
        else:
            kwargs["pool_size"] = 5
            kwargs["max_overflow"] = 10
    return create_engine(url, **kwargs)


def get_cached_engine(url: str | URL) -> Engine:
    key = _cache_key(url)
    with _ENGINE_LOCK:
        engine = _ENGINE_CACHE.get(key)
        if engine is None:
            engine = create_db_engine(url)
            _ENGINE_CACHE[key] = engine
        return engine


def dispose_engines() -> None:
    with _ENGINE_LOCK:
        for engine in _ENGINE_CACHE.values():
            engine.dispose()
        _ENGINE_CACHE.clear()


def _require_engine_url(settings: Settings, fallback_path: Path) -> str | URL:
    if settings.normalized_database_url:
        return settings.normalized_database_url
    if settings.is_vercel:
        raise RuntimeError(
            "DATABASE_URL is required on Vercel. Configure a Neon PostgreSQL connection string."
        )
    return _sqlite_url(fallback_path)


def get_jobs_engine(settings: Settings | None = None) -> Engine:
    settings = settings or get_settings()
    return get_cached_engine(_require_engine_url(settings, settings.jobs_db_path))


def get_trends_engine(settings: Settings | None = None) -> Engine:
    settings = settings or get_settings()
    return get_cached_engine(_require_engine_url(settings, settings.trends_db_path))


def _ensure_legacy_sqlite_columns(jobs_engine: Engine, trends_engine: Engine) -> None:
    """Backfill newly added columns when opening an older local SQLite file."""
    if jobs_engine.dialect.name == "sqlite":
        with jobs_engine.begin() as conn:
            cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(job_snapshots)")).fetchall()
            }
            if cols and "is_tech_role" not in cols:
                conn.execute(
                    text(
                        "ALTER TABLE job_snapshots "
                        "ADD COLUMN is_tech_role BOOLEAN NOT NULL DEFAULT 1"
                    )
                )
            if cols and "location" not in cols:
                conn.execute(
                    text("ALTER TABLE job_snapshots ADD COLUMN location TEXT NOT NULL DEFAULT ''")
                )
            if cols and "is_remote" not in cols:
                conn.execute(
                    text(
                        "ALTER TABLE job_snapshots ADD COLUMN is_remote BOOLEAN NOT NULL DEFAULT 1"
                    )
                )
    if trends_engine.dialect.name == "sqlite":
        with trends_engine.begin() as conn:
            cols = {
                row[1]
                for row in conn.execute(text("PRAGMA table_info(skill_trends)")).fetchall()
            }
            additions = [
                ("slope_per_day", "FLOAT NOT NULL DEFAULT 0.0"),
                ("sample_size", "INTEGER NOT NULL DEFAULT 0"),
                ("window_days", "INTEGER NOT NULL DEFAULT 30"),
                ("contains_simulated", "BOOLEAN NOT NULL DEFAULT 0"),
                ("low_sample_warning", "BOOLEAN NOT NULL DEFAULT 0"),
            ]
            if cols:
                for col_name, col_def in additions:
                    if col_name not in cols:
                        conn.execute(
                            text(f"ALTER TABLE skill_trends ADD COLUMN {col_name} {col_def}")
                        )


def initialize_databases(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    jobs_engine = get_jobs_engine(settings)
    trends_engine = get_trends_engine(settings)
    job_snapshots.create(jobs_engine, checkfirst=True)
    pipeline_runs.create(jobs_engine, checkfirst=True)
    skill_trends.create(trends_engine, checkfirst=True)
    skill_daily_metrics.create(trends_engine, checkfirst=True)
    _ensure_legacy_sqlite_columns(jobs_engine, trends_engine)


@contextmanager
def connect(engine: Engine) -> Iterator[Connection]:
    with engine.begin() as connection:
        yield connection
