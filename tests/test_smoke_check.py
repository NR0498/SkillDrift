from datetime import UTC, datetime

from fastapi.testclient import TestClient

from scripts.smoke_check import verify_deployment
from skilldrift.api_app import create_app, get_repository, get_search
from skilldrift.config import Settings
from tests.test_api import FakeRepository, FakeSearch


class FreshRepository(FakeRepository):
    def dataset_stats(self):
        stats = super().dataset_stats()
        stats["latest_snapshot"] = datetime.now(UTC).date().isoformat()
        return stats


def test_smoke_check_passes_against_healthy_app():
    test_app = create_app(Settings(environment="development", rate_limit_enabled=False))
    test_app.dependency_overrides[get_repository] = FreshRepository
    test_app.dependency_overrides[get_search] = FakeSearch
    try:
        with TestClient(test_app) as client:
            failures = verify_deployment(
                "http://testserver",
                strict_solr=True,
                require_zero_simulated=True,
                session=client,
            )
            assert failures == []
    finally:
        test_app.dependency_overrides.clear()


def test_smoke_check_detects_degraded_solr_and_stale_data():
    test_app = create_app(Settings(environment="development", rate_limit_enabled=False))
    test_app.dependency_overrides[get_repository] = FakeRepository  # 2026-06-19 is stale vs Dec
    test_app.dependency_overrides[get_search] = lambda: FakeSearch(solr_ok=False)
    try:
        with TestClient(test_app) as client:
            failures = verify_deployment(
                "http://testserver",
                strict_solr=True,
                max_age_hours=36,
                session=client,
            )
            assert any("Solr unavailable" in f for f in failures)
            assert any("stale" in f for f in failures)
    finally:
        test_app.dependency_overrides.clear()
