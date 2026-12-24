import os
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from skilldrift.config import Settings
from skilldrift.db import job_snapshots, pipeline_runs, skill_daily_metrics, skill_trends
from skilldrift.trends import compute_linear_slope, run_trend_engine


def _configure_spark_env() -> None:
    python_exe = str(Path(sys.executable).resolve())
    os.environ["PYSPARK_PYTHON"] = python_exe
    os.environ["PYSPARK_DRIVER_PYTHON"] = python_exe
    if os.name == "nt":
        java_root = Path(__file__).resolve().parent.parent / ".tools" / "java17"
        java_homes = sorted(
            (p for p in java_root.glob("jdk-*") if (p / "bin" / "java.exe").is_file()),
            reverse=True,
        )
        if java_homes:
            os.environ["JAVA_HOME"] = str(java_homes[0])
            os.environ["PATH"] = f"{java_homes[0]}\\bin;{os.environ.get('PATH', '')}"


def _memory_engine():
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def test_compute_linear_slope():
    assert compute_linear_slope([10.0]) == 0.0
    assert compute_linear_slope([10.0, 12.0, 14.0]) == 2.0
    assert compute_linear_slope([14.0, 12.0, 10.0]) == -2.0


def test_run_trend_engine_excludes_simulated_non_tech_and_noisy_golang_tags():
    _configure_spark_env()
    engine = _memory_engine()
    job_snapshots.create(engine)
    pipeline_runs.create(engine)
    skill_trends.create(engine)
    skill_daily_metrics.create(engine)

    with engine.begin() as conn:
        conn.execute(
            job_snapshots.insert(),
            [
                # Day 1 real tech jobs: 0/2 python, noisy golang tag on both
                {
                    "id": "j1",
                    "title": "Frontend Engineer",
                    "company": "A",
                    "tags": "react, golang",
                    "description": "Ready to go build React apps",
                    "snapshot_date": date(2026, 6, 18),
                    "source": "remoteok",
                    "source_url": "https://example.com/1",
                    "is_tech_role": True,
                },
                {
                    "id": "j2",
                    "title": "Backend Engineer",
                    "company": "B",
                    "tags": "java, golang",
                    "description": "Java services",
                    "snapshot_date": date(2026, 6, 18),
                    "source": "remoteok",
                    "source_url": "https://example.com/2",
                    "is_tech_role": True,
                },
                # Day 1 non-tech role (should be excluded from tech denominator)
                {
                    "id": "j3",
                    "title": "Payroll Specialist",
                    "company": "C",
                    "tags": "golang",
                    "description": "Payroll",
                    "snapshot_date": date(2026, 6, 18),
                    "source": "remoteok",
                    "source_url": "https://example.com/3",
                    "is_tech_role": False,
                },
                # Day 1 simulated row (should be excluded by default)
                {
                    "id": "j-sim",
                    "title": "Rust Engineer",
                    "company": "Sim",
                    "tags": "rust",
                    "description": "Rust",
                    "snapshot_date": date(2026, 6, 17),
                    "source": "remoteok:simulated",
                    "source_url": "https://example.com/sim",
                    "is_tech_role": True,
                },
                # Day 2 real tech jobs: 1/2 python, 0/2 golang
                {
                    "id": "j1",
                    "title": "Python Backend Engineer",
                    "company": "A",
                    "tags": "python, golang",
                    "description": "FastAPI and Python APIs",
                    "snapshot_date": date(2026, 6, 19),
                    "source": "remoteok",
                    "source_url": "https://example.com/1",
                    "is_tech_role": True,
                },
                {
                    "id": "j2",
                    "title": "Backend Engineer",
                    "company": "B",
                    "tags": "java, golang",
                    "description": "Java services",
                    "snapshot_date": date(2026, 6, 19),
                    "source": "remoteok",
                    "source_url": "https://example.com/2",
                    "is_tech_role": True,
                },
            ],
        )

    results = run_trend_engine(
        threshold=0.3,
        jobs_engine=engine,
        trends_engine=engine,
        upload_summary=False,
        window_days=30,
        include_simulated=False,
        tech_only=True,
        settings=Settings(s3_bucket=""),
    )
    by_skill = {r["skill"]: r for r in results}

    # Simulated day 2026-06-17 must be excluded -> only 2 snapshots
    assert by_skill["python"]["snapshots"] == 2
    assert by_skill["python"]["contains_simulated"] is False
    assert by_skill["python"]["current_pct"] == 50.0
    assert by_skill["python"]["drift"] == 50.0
    assert by_skill["python"]["status"] == "rising"
    # Noisy "golang" tags + English "go" must yield 0.0%
    assert by_skill["golang"]["current_pct"] == 0.0
    assert by_skill["golang"]["drift"] == 0.0

    with engine.connect() as conn:
        daily_count = len(conn.execute(select(skill_daily_metrics)).all())
        runs = conn.execute(select(pipeline_runs)).mappings().all()
    assert daily_count == len(results) * 2
    assert runs[-1]["stage"] == "trends"
    assert runs[-1]["status"] == "success"
