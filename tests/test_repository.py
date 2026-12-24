import json
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from skilldrift.db import job_snapshots, skill_daily_metrics, skill_trends
from skilldrift.repository import TrendRepository


def memory_engine():
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def test_repository_orders_rising_decodes_detail_and_computes_stats():
    engine = memory_engine()
    job_snapshots.create(engine)
    skill_trends.create(engine)
    skill_daily_metrics.create(engine)

    with engine.begin() as connection:
        connection.execute(
            job_snapshots.insert(),
            [
                {
                    "id": "job-1",
                    "title": "Senior Python Engineer",
                    "company": "Acme",
                    "tags": "python",
                    "description": "FastAPI",
                    "snapshot_date": date(2026, 6, 19),
                    "source": "remoteok",
                    "source_url": "https://example.com/1",
                    "is_tech_role": True,
                }
            ],
        )
        connection.execute(
            skill_trends.insert(),
            [
                {
                    "skill": "python",
                    "drift": 2.5,
                    "slope_per_day": 1.25,
                    "current_pct": 14.0,
                    "snapshots": 2,
                    "sample_size": 250,
                    "window_days": 30,
                    "contains_simulated": False,
                    "low_sample_warning": False,
                    "status": "rising",
                    "trend_json": json.dumps(
                        [{"date": "2026-06-18", "pct": 11.5}, {"date": "2026-06-19", "pct": 14.0}]
                    ),
                },
                {
                    "skill": "java",
                    "drift": -1.0,
                    "slope_per_day": -0.5,
                    "current_pct": 8.0,
                    "snapshots": 2,
                    "sample_size": 250,
                    "window_days": 30,
                    "contains_simulated": False,
                    "low_sample_warning": False,
                    "status": "declining",
                    "trend_json": "[]",
                },
            ],
        )
        connection.execute(
            skill_daily_metrics.insert(),
            [
                {
                    "skill": "python",
                    "snapshot_date": date(2026, 6, 18),
                    "mention_count": 28,
                    "total_jobs": 243,
                    "demand_pct": 11.5,
                    "is_simulated": False,
                },
                {
                    "skill": "python",
                    "snapshot_date": date(2026, 6, 19),
                    "mention_count": 35,
                    "total_jobs": 250,
                    "demand_pct": 14.0,
                    "is_simulated": False,
                },
            ],
        )

    repository = TrendRepository(engine, jobs_engine=engine)
    assert repository.list_trending("all", 10)[0]["skill"] == "python"
    assert repository.list_trending("declining", 10)[0]["skill"] == "java"
    assert repository.get_skill("Python")["trend"][-1]["pct"] == 14.0
    assert repository.get_skill("Python", window_days=1)["snapshots"] == 1

    stats = repository.dataset_stats()
    assert stats["total_records"] == 1
    assert stats["tech_records"] == 1
    assert stats["real_records"] == 1
    assert stats["simulated_records"] == 0
    assert stats["sources"] == ["remoteok"]
