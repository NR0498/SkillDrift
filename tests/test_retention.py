from datetime import date
from unittest.mock import MagicMock

import pandas as pd
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import StaticPool

from skilldrift.config import Settings
from skilldrift.db import job_snapshots, pipeline_runs, skill_daily_metrics
from skilldrift.retention import archive_and_prune_snapshots


def _memory_engine():
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def _seed_snapshots(engine):
    job_snapshots.create(engine)
    pipeline_runs.create(engine)
    skill_daily_metrics.create(engine)
    with engine.begin() as conn:
        conn.execute(
            job_snapshots.insert(),
            [
                {
                    "id": "old-job",
                    "title": "Old Python Role",
                    "company": "LegacyCo",
                    "tags": "python",
                    "description": "Old posting",
                    "snapshot_date": date(2025, 1, 1),
                    "source": "remoteok",
                    "source_url": "https://remoteok.com/old",
                    "is_tech_role": True,
                },
                {
                    "id": "recent-job",
                    "title": "Recent Rust Role",
                    "company": "NewCo",
                    "tags": "rust",
                    "description": "Fresh posting",
                    "snapshot_date": date(2026, 6, 15),
                    "source": "remotive",
                    "source_url": "https://remotive.com/recent",
                    "is_tech_role": True,
                },
            ],
        )
        conn.execute(
            skill_daily_metrics.insert(),
            [
                {
                    "skill": "python",
                    "snapshot_date": date(2025, 1, 1),
                    "mention_count": 10,
                    "total_jobs": 100,
                    "demand_pct": 10.0,
                    "is_simulated": False,
                }
            ],
        )


def test_retention_archives_to_s3_prunes_old_and_preserves_daily_metrics():
    engine = _memory_engine()
    _seed_snapshots(engine)
    fake_s3 = MagicMock()

    summary = archive_and_prune_snapshots(
        retention_days=180,
        dry_run=False,
        reference_date=date(2026, 6, 19),
        engine=engine,
        settings=Settings(s3_bucket="skilldrift-archives"),
        s3_client=fake_s3,
    )
    assert summary["archived_rows"] == 1
    assert summary["deleted_rows"] == 1
    assert summary["archive_uri"].startswith("s3://skilldrift-archives/archives/job_snapshots/")
    fake_s3.put_object.assert_called_once()

    with engine.connect() as conn:
        remaining = conn.execute(select(job_snapshots.c.id)).scalars().all()
        metrics_count = conn.execute(
            select(func.count()).select_from(skill_daily_metrics)
        ).scalar_one()
    assert remaining == ["recent-job"]
    assert metrics_count == 1


def test_retention_dry_run_writes_local_parquet_without_deleting(tmp_path):
    engine = _memory_engine()
    _seed_snapshots(engine)

    summary = archive_and_prune_snapshots(
        retention_days=180,
        dry_run=True,
        local_archive_dir=tmp_path,
        reference_date=date(2026, 6, 19),
        engine=engine,
        settings=Settings(s3_bucket=""),
    )
    assert summary["archived_rows"] == 1
    assert summary["deleted_rows"] == 0
    df = pd.read_parquet(summary["archive_uri"])
    assert len(df) == 1
    assert df.iloc[0]["id"] == "old-job"

    with engine.connect() as conn:
        total = conn.execute(select(func.count()).select_from(job_snapshots)).scalar_one()
    assert total == 2


def test_retention_rejects_short_window():
    engine = _memory_engine()
    with pytest.raises(ValueError, match="at least 7"):
        archive_and_prune_snapshots(retention_days=3, engine=engine)
