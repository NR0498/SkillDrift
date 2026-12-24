from fastapi.testclient import TestClient

from skilldrift.api_app import app, create_app, get_repository, get_search
from skilldrift.config import Settings
from skilldrift.db import dispose_engines, get_jobs_engine, get_trends_engine


class FakeRepository:
    def __init__(self, healthy: bool = True) -> None:
        self.healthy = healthy

    def ping(self):
        return self.healthy

    def list_trending(self, direction, limit):
        return [
            {
                "skill": "python",
                "drift": 1.25,
                "slope_per_day": 0.2,
                "current_pct": 12.5,
                "snapshots": 7,
                "sample_size": 400,
                "window_days": 30,
                "contains_simulated": False,
                "low_sample_warning": False,
                "status": "rising",
            }
        ][:limit]

    def get_skill(self, skill_name, window_days=None):
        if skill_name.lower() != "python":
            return None
        return {
            "skill": "python",
            "drift": 1.25,
            "slope_per_day": 0.2,
            "current_pct": 12.5,
            "snapshots": 7,
            "sample_size": 400,
            "window_days": window_days or 30,
            "contains_simulated": False,
            "low_sample_warning": False,
            "status": "rising",
            "trend": [{"date": "2026-06-19", "pct": 12.5, "mentions": 50, "total_jobs": 400}],
        }

    def dataset_stats(self):
        return {
            "total_records": 400,
            "distinct_jobs": 400,
            "tech_records": 380,
            "snapshot_count": 7,
            "real_records": 400,
            "simulated_records": 0,
            "tracked_skills": 26,
            "rising_skills": 5,
            "stable_skills": 18,
            "declining_skills": 3,
            "latest_snapshot": "2026-06-19",
            "computed_at": "2026-06-19T12:00:00+00:00",
            "sources": ["arbeitnow", "remoteok", "remotive"],
        }


class FakeSearch:
    def __init__(self, solr_ok: bool = True, fallback_ok: bool = True) -> None:
        self.solr_ok = solr_ok
        self.fallback_ok = fallback_ok

    def ping(self):
        return self.solr_ok

    def database_fallback_available(self):
        return self.fallback_ok

    def search(self, query, limit, offset=0, location=None, include_remote=True):
        return {
            "total": 1,
            "limit": limit,
            "offset": offset,
            "engine": "solr" if self.solr_ok else "database_fallback",
            "items": [
                {
                    "id": "1",
                    "title": "Python Engineer",
                    "company": "Example",
                    "tags": "python",
                    "description": "Long description " * 40,
                    "location": location or "Worldwide",
                    "is_remote": True,
                    "source": "test",
                    "source_url": "https://example.com/job/1",
                }
            ][:limit],
        }


def test_api_contracts_caching_etag_and_security_headers():
    app.dependency_overrides[get_repository] = FakeRepository
    app.dependency_overrides[get_search] = FakeSearch
    try:
        with TestClient(app) as client:
            health = client.get("/health")
            assert health.status_code == 200
            assert health.headers["cache-control"] == "no-store"
            body = health.json()
            assert body["status"] == "ok"
            assert body["solr"] == "ok"
            assert body["search_mode"] == "solr"
            assert health.headers["x-content-type-options"] == "nosniff"
            assert health.headers["x-frame-options"] == "DENY"
            csp = health.headers["content-security-policy"]
            assert "script-src 'self'" in csp
            assert "font-src 'self'" in csp
            assert "media-src 'self'" in csp
            assert "fonts.googleapis.com" not in csp
            assert "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]

            stats = client.get("/stats")
            assert stats.status_code == 200
            assert stats.json()["real_records"] == 400
            assert "s-maxage=300" in stats.headers["cache-control"]
            etag = stats.headers["etag"]
            assert etag.startswith('W/"')
            cached_stats = client.get("/stats", headers={"If-None-Match": etag})
            assert cached_stats.status_code == 304

            trending = client.get("/skills/trending?direction=rising")
            assert trending.status_code == 200
            assert trending.json()[0]["skill"] == "python"
            assert client.get(
                "/skills/trending?direction=rising",
                headers={"If-None-Match": trending.headers["etag"]},
            ).status_code == 304

            detail = client.get("/skills/python?window_days=14")
            assert detail.status_code == 200
            assert detail.json()["trend"][0]["pct"] == 12.5
            assert detail.json()["window_days"] == 14
            assert client.get("/skills/unknown").status_code == 404

            search_resp = client.get(
                "/search?q=python&location=India&include_remote=true&limit=10&offset=0",
                headers={"Accept-Encoding": "gzip"},
            )
            assert search_resp.status_code == 200
            assert search_resp.headers.get("content-encoding") == "gzip"
            assert "s-maxage=120" in search_resp.headers["cache-control"]
            search = search_resp.json()
            assert search["total"] == 1
            assert search["engine"] == "solr"
            assert search["location"] == "India"
            assert search["include_remote"] is True
            assert search["items"][0]["location"] == "India"

            # Location-only search is allowed without a keyword
            loc_only = client.get("/search?location=Germany&include_remote=false")
            assert loc_only.status_code == 200
            assert loc_only.json()["query"] == ""
            assert loc_only.json()["location"] == "Germany"
            assert loc_only.json()["include_remote"] is False

            assert client.get("/search?q=x").status_code == 422
            assert client.get("/search").status_code == 422

            # Static, self-hosted fonts, modular JS, and SEO routes
            assert client.get("/").status_code == 200
            assert client.get("/styles.css").status_code == 200
            assert client.get("/static/js/main.js").status_code == 200
            assert client.get("/static/js/location.js").status_code == 200
            assert client.get("/static/js/charts.js").status_code == 200
            font_resp = client.get("/static/fonts/public-sans.woff2")
            assert font_resp.status_code == 200
            assert "immutable" in font_resp.headers["cache-control"]
            video_resp = client.get("/static/media/skilldrift-intro.webm")
            assert video_resp.status_code == 200
            assert "max-age=86400" in video_resp.headers["cache-control"]
            poster_resp = client.get("/static/media/skilldrift-intro-poster.jpg")
            assert poster_resp.status_code == 200
            assert client.get("/static/img/favicon.svg").status_code == 200
            assert client.get("/favicon.ico").status_code == 200
            assert client.get("/robots.txt").status_code == 200
            assert client.get("/sitemap.xml").status_code == 200
            assert client.get("/site.webmanifest").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_health_degraded_and_unhealthy_semantics():
    app.dependency_overrides[get_repository] = lambda: FakeRepository(healthy=True)
    app.dependency_overrides[get_search] = lambda: FakeSearch(solr_ok=False, fallback_ok=True)
    try:
        with TestClient(app) as client:
            degraded = client.get("/health")
            assert degraded.status_code == 200
            assert degraded.json()["status"] == "degraded"
            assert degraded.json()["solr"] == "unavailable"
            assert degraded.json()["search_mode"] == "database_fallback"
    finally:
        app.dependency_overrides.clear()

    app.dependency_overrides[get_repository] = lambda: FakeRepository(healthy=False)
    app.dependency_overrides[get_search] = lambda: FakeSearch(solr_ok=False, fallback_ok=False)
    try:
        with TestClient(app) as client:
            down = client.get("/health")
            assert down.status_code == 503
            assert down.json()["status"] == "unhealthy"
            assert down.json()["database"] == "unavailable"
    finally:
        app.dependency_overrides.clear()


def test_production_disables_docs_enables_hsts_and_rate_limits():
    prod_settings = Settings(
        environment="production",
        rate_limit_enabled=True,
        rate_limit_search_per_minute=2,
        rate_limit_default_per_minute=5,
    )
    prod_app = create_app(prod_settings)
    prod_app.dependency_overrides[get_repository] = FakeRepository
    prod_app.dependency_overrides[get_search] = FakeSearch
    try:
        with TestClient(prod_app) as client:
            assert client.get("/docs").status_code == 404
            assert client.get("/redoc").status_code == 404
            assert client.get("/openapi.json").status_code == 404

            r1 = client.get("/search?q=python")
            r2 = client.get("/search?q=python")
            r3 = client.get("/search?q=python")
            assert r1.status_code == 200
            assert "strict-transport-security" in r1.headers
            assert r2.status_code == 200
            assert r3.status_code == 429
            assert "retry-after" in r3.headers
    finally:
        prod_app.dependency_overrides.clear()


def test_engine_cache_reuses_singleton_engine(tmp_path):
    cfg = Settings(
        database_url=None,
        jobs_db_path=tmp_path / "jobs.db",
        trends_db_path=tmp_path / "trends.db",
    )
    try:
        e1 = get_jobs_engine(cfg)
        e2 = get_jobs_engine(cfg)
        t1 = get_trends_engine(cfg)
        t2 = get_trends_engine(cfg)
        assert e1 is e2
        assert t1 is t2
    finally:
        dispose_engines()
