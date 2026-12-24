from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="skilldrift_e2e_"))
    os.environ["ENVIRONMENT"] = "development"
    os.environ["DATABASE_URL"] = ""
    os.environ["JOBS_DB_PATH"] = str(tmp_dir / "jobs.db")
    os.environ["TRENDS_DB_PATH"] = str(tmp_dir / "trends.db")
    os.environ["SOLR_URL"] = "http://127.0.0.1:1/solr/jobs_core"
    os.environ["SOLR_TIMEOUT_SECONDS"] = "0.2"
    os.environ["CORS_ORIGINS"] = "http://127.0.0.1:8123,http://localhost:8123"
    os.environ["RATE_LIMIT_ENABLED"] = "false"

    from skilldrift.api_app import create_app
    from skilldrift.config import Settings
    from skilldrift.db import (
        get_jobs_engine,
        get_trends_engine,
        initialize_databases,
        job_snapshots,
        skill_trends,
    )

    cfg = Settings(
        environment="development",
        database_url=None,
        jobs_db_path=tmp_dir / "jobs.db",
        trends_db_path=tmp_dir / "trends.db",
        solr_url="http://127.0.0.1:1/solr/jobs_core",
        solr_timeout_seconds=0.2,
        cors_origins="http://127.0.0.1:8123,http://localhost:8123",
        rate_limit_enabled=False,
    )
    initialize_databases(cfg)

    jobs_engine = get_jobs_engine(cfg)
    trends_engine = get_trends_engine(cfg)

    sources_cycle = ["remoteok", "remotive", "arbeitnow", "himalayas", "jobicy"]
    seed_jobs = []
    for idx in range(1, 26):
        if idx <= 3:
            location, is_remote = "Bengaluru, India", True
        elif idx <= 6:
            location, is_remote = "Berlin, Germany", False
        elif idx <= 8:
            location, is_remote = "United States", True
        else:
            location, is_remote = "Worldwide", True
        seed_jobs.append(
            {
                "id": f"e2e-py-{idx}",
                "title": f"Senior Python Engineer #{idx}",
                "company": f"TechCo {idx}",
                "tags": "python, fastapi, postgresql",
                "description": f"Build scalable Python backend APIs for team #{idx}.",
                "location": location,
                "is_remote": is_remote,
                "snapshot_date": date(2026, 6, 19),
                "source": sources_cycle[(idx - 1) % len(sources_cycle)],
                "source_url": "javascript:alert(1)"
                if idx == 1
                else f"https://example.com/jobs/{idx}",
                "is_tech_role": True,
            }
        )

    seed_trends = [
        {
            "skill": "python",
            "drift": 2.4,
            "slope_per_day": 0.4,
            "current_pct": 18.4,
            "snapshots": 7,
            "sample_size": 420,
            "window_days": 30,
            "contains_simulated": False,
            "low_sample_warning": False,
            "status": "rising",
            "trend_json": json.dumps(
                [
                    {"date": "2026-06-13", "pct": 16.0, "mentions": 64, "total_jobs": 400},
                    {"date": "2026-06-16", "pct": 17.2, "mentions": 70, "total_jobs": 407},
                    {"date": "2026-06-19", "pct": 18.4, "mentions": 77, "total_jobs": 420},
                ]
            ),
        },
        {
            "skill": "react",
            "drift": 0.9,
            "slope_per_day": 0.15,
            "current_pct": 12.1,
            "snapshots": 7,
            "sample_size": 420,
            "window_days": 30,
            "contains_simulated": False,
            "low_sample_warning": False,
            "status": "rising",
            "trend_json": json.dumps(
                [
                    {"date": "2026-06-13", "pct": 11.2, "mentions": 45, "total_jobs": 400},
                    {"date": "2026-06-16", "pct": 11.7, "mentions": 48, "total_jobs": 407},
                    {"date": "2026-06-19", "pct": 12.1, "mentions": 51, "total_jobs": 420},
                ]
            ),
        },
        {
            "skill": "sql",
            "drift": 0.05,
            "slope_per_day": 0.01,
            "current_pct": 14.0,
            "snapshots": 7,
            "sample_size": 420,
            "window_days": 30,
            "contains_simulated": False,
            "low_sample_warning": False,
            "status": "stable",
            "trend_json": json.dumps(
                [
                    {"date": "2026-06-13", "pct": 13.95, "mentions": 56, "total_jobs": 400},
                    {"date": "2026-06-19", "pct": 14.0, "mentions": 59, "total_jobs": 420},
                ]
            ),
        },
        {
            "skill": "docker",
            "drift": -0.8,
            "slope_per_day": -0.13,
            "current_pct": 8.2,
            "snapshots": 7,
            "sample_size": 420,
            "window_days": 30,
            "contains_simulated": False,
            "low_sample_warning": False,
            "status": "declining",
            "trend_json": json.dumps(
                [
                    {"date": "2026-06-13", "pct": 9.0, "mentions": 36, "total_jobs": 400},
                    {"date": "2026-06-19", "pct": 8.2, "mentions": 34, "total_jobs": 420},
                ]
            ),
        },
    ]

    with jobs_engine.begin() as conn:
        conn.execute(job_snapshots.insert(), seed_jobs)
    with trends_engine.begin() as conn:
        conn.execute(skill_trends.insert(), seed_trends)

    app = create_app(cfg)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=8123,
        log_level="warning",
        timeout_keep_alive=1,
        timeout_graceful_shutdown=1,
    )


if __name__ == "__main__":
    main()
