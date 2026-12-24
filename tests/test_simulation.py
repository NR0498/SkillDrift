from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import StaticPool

from skilldrift.config import Settings
from skilldrift.db import job_snapshots
from skilldrift.simulation import simulate_history


def memory_engine():
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def test_simulation_is_idempotent_with_fixed_seed():
    engine = memory_engine()
    job_snapshots.create(engine)
    today = datetime.now(UTC).date()
    with engine.begin() as connection:
        connection.execute(
            job_snapshots.insert(),
            {
                "id": "job-1",
                "title": "Senior Python Engineer",
                "company": "Example",
                "tags": "python, llm",
                "description": "Build production APIs",
                "snapshot_date": today,
                "source": "test",
                "source_url": "https://example.com/job",
                "is_tech_role": True,
            },
        )

    first = simulate_history(
        days=3,
        seed=7,
        engine=engine,
        settings=Settings(environment="development"),
    )
    second = simulate_history(
        days=3,
        seed=7,
        engine=engine,
        settings=Settings(environment="development"),
    )
    with engine.connect() as connection:
        total = connection.execute(select(func.count()).select_from(job_snapshots)).scalar_one()

    assert first > 0
    assert second == 0
    assert total == first + 1


def test_simulation_refuses_to_run_in_production_by_default():
    engine = memory_engine()
    job_snapshots.create(engine)
    with pytest.raises(RuntimeError, match="production"):
        simulate_history(
            days=3,
            seed=7,
            engine=engine,
            settings=Settings(environment="production"),
        )
