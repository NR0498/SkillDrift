import asyncio
from datetime import UTC, date, datetime

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from scripts.launch_audit import run_launch_audit
from scripts.load_smoke import run_load_smoke
from scripts.purge_simulated import purge_simulated_data
from skilldrift.api_app import create_app, get_repository, get_search
from skilldrift.config import Settings
from skilldrift.db import job_snapshots, skill_daily_metrics
from tests.test_api import FakeRepository, FakeSearch


class ProdReadyRepository(FakeRepository):
    def dataset_stats(self):
        stats = super().dataset_stats()
        stats["latest_snapshot"] = datetime.now(UTC).date().isoformat()
        stats["snapshot_count"] = 7
        stats["simulated_records"] = 0
        return stats


def _memory_engine():
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def test_purge_simulated_data_dry_run_and_confirm():
    engine = _memory_engine()
    job_snapshots.create(engine)
    skill_daily_metrics.create(engine)

    with engine.begin() as conn:
        conn.execute(
            job_snapshots.insert(),
            [
                {
                    "id": "sim-1",
                    "title": "Sim Job",
                    "company": "Demo",
                    "tags": "python",
                    "description": "Simulated",
                    "snapshot_date": date(2026, 6, 15),
                    "source": "remoteok:simulated",
                    "source_url": "https://example.com/sim",
                    "is_tech_role": True,
                },
                {
                    "id": "real-1",
                    "title": "Real Python Job",
                    "company": "RealCo",
                    "tags": "python",
                    "description": "Real posting",
                    "snapshot_date": date(2026, 6, 19),
                    "source": "remotive",
                    "source_url": "https://example.com/real",
                    "is_tech_role": True,
                },
            ],
        )
        conn.execute(
            skill_daily_metrics.insert(),
            [
                {
                    "skill": "python",
                    "snapshot_date": date(2026, 6, 15),
                    "mention_count": 1,
                    "total_jobs": 1,
                    "demand_pct": 100.0,
                    "is_simulated": True,
                }
            ],
        )

    dry = purge_simulated_data(dry_run=True, jobs_engine=engine, trends_engine=engine)
    assert dry["before_simulated_jobs"] == 1
    assert dry["deleted_jobs"] == 0
    assert dry["remaining_simulated_jobs"] == 1

    purged = purge_simulated_data(dry_run=False, jobs_engine=engine, trends_engine=engine)
    assert purged["deleted_jobs"] == 1
    assert purged["deleted_daily_metrics"] == 1
    assert purged["remaining_simulated_jobs"] == 0
    assert purged["remaining_real_jobs"] == 1
    assert purged["real_snapshot_days"] == 1


def test_launch_audit_passes_on_production_ready_app_and_flags_dev_gaps():
    prod_app = create_app(Settings(environment="production", rate_limit_enabled=False))
    prod_app.dependency_overrides[get_repository] = ProdReadyRepository
    prod_app.dependency_overrides[get_search] = FakeSearch
    try:
        with TestClient(prod_app) as client:
            failures = run_launch_audit(
                "http://testserver",
                expect_production_lockdown=True,
                require_zero_simulated=True,
                min_snapshot_days=7,
                strict_solr=True,
                session=client,
            )
            assert failures == []
    finally:
        prod_app.dependency_overrides.clear()

    dev_app = create_app(Settings(environment="development", rate_limit_enabled=False))
    dev_app.dependency_overrides[get_repository] = FakeRepository
    dev_app.dependency_overrides[get_search] = FakeSearch
    try:
        with TestClient(dev_app) as client:
            failures = run_launch_audit(
                "http://testserver",
                expect_production_lockdown=True,
                min_snapshot_days=7,
                session=client,
            )
            assert any("/docs" in f for f in failures)
            assert any("Strict-Transport-Security" in f for f in failures)
    finally:
        dev_app.dependency_overrides.clear()


def test_load_smoke_meets_p95_and_zero_5xx_under_concurrency():
    prod_app = create_app(Settings(environment="production", rate_limit_enabled=False))
    prod_app.dependency_overrides[get_repository] = ProdReadyRepository
    prod_app.dependency_overrides[get_search] = FakeSearch
    try:
        transport = httpx.ASGITransport(app=prod_app)
        summary = asyncio.run(
            run_load_smoke(
                "http://testserver",
                concurrency=6,
                duration_seconds=1.0,
                transport=transport,
            )
        )
        assert summary.total_requests >= 20
        assert summary.server_error_count == 0
        assert summary.client_error_count == 0
        assert summary.p95_ms < 500.0
    finally:
        prod_app.dependency_overrides.clear()
