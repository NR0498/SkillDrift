from datetime import date
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from skilldrift.config import Settings
from skilldrift.db import job_snapshots, pipeline_runs
from skilldrift.ingestion import fetch_all_jobs, save_snapshot


def _memory_engine():
    return create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def _mock_response(payload):
    resp = MagicMock()
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


def test_fetch_all_jobs_multi_provider_and_partial_failure():
    settings = Settings(enabled_providers="remoteok,remotive,arbeitnow,himalayas,jobicy")

    def fake_get(url, **kwargs):
        if "remoteok" in url:
            return _mock_response(
                [
                    {"legal": "RemoteOK attribution notice"},
                    {
                        "id": "101",
                        "position": "Senior Python Engineer â€” Remote",
                        "company": "Acme",
                        "tags": ["python", "fastapi"],
                        "description": "<p>Build APIs</p>",
                        "location": "Worldwide",
                        "url": "https://remoteok.com/remote-jobs/101",
                    },
                    {
                        "id": "102",
                        "position": "Payroll Specialist",
                        "company": "NonTech Co",
                        "tags": ["golang", "finance"],
                        "description": "Process payroll",
                        "location": "USA",
                        "url": "javascript:alert(1)",
                    },
                ]
            )
        if "remotive" in url:
            raise RuntimeError("Remotive temporary 503")
        if "himalayas" in url:
            return _mock_response(
                {
                    "jobs": [
                        {
                            "guid": "him-1",
                            "title": "ML Platform Engineer",
                            "companyName": "PeakAI",
                            "categories": ["Python", "Machine Learning"],
                            "description": "Build PyTorch pipelines",
                            "locationRestrictions": ["India", "Singapore"],
                            "applicationLink": "https://himalayas.app/jobs/him-1",
                        }
                    ]
                }
            )
        if "jobicy" in url:
            return _mock_response(
                {
                    "jobs": [
                        {
                            "id": "jc-9",
                            "jobTitle": "Go Backend Engineer",
                            "companyName": "CloudScale",
                            "jobIndustry": ["Engineering", "Go"],
                            "jobDescription": "Write distributed Go microservices",
                            "jobGeo": "Europe",
                            "url": "https://jobicy.com/jobs/jc-9",
                        }
                    ]
                }
            )
        return _mock_response(
            {
                "data": [
                    {
                        "slug": "rust-dev-1",
                        "title": "Rust Systems Developer",
                        "company_name": "CoreIO",
                        "tags": ["rust", "linux"],
                        "description": "<b>Systems programming</b>",
                        "location": "Berlin, Germany",
                        "remote": False,
                        "url": "https://www.arbeitnow.com/jobs/rust-dev-1",
                    }
                ]
            }
        )

    fake_session = MagicMock()
    fake_session.__enter__.return_value = fake_session
    fake_session.get.side_effect = fake_get

    with patch("skilldrift.ingestion._session", return_value=fake_session):
        jobs, errors = fetch_all_jobs(settings=settings)

    assert len(errors) == 1
    assert "remotive" in errors[0]
    assert len(jobs) == 5

    by_title = {job["title"]: job for job in jobs}
    assert "Senior Python Engineer — Remote" in by_title
    assert by_title["Senior Python Engineer — Remote"]["is_tech_role"] is True
    assert by_title["Payroll Specialist"]["is_tech_role"] is False
    assert by_title["Payroll Specialist"]["source_url"] is None
    assert by_title["Rust Systems Developer"]["source"] == "arbeitnow"
    assert by_title["Rust Systems Developer"]["location"] == "Berlin, Germany"
    assert by_title["Rust Systems Developer"]["is_remote"] is False
    assert by_title["ML Platform Engineer"]["source"] == "himalayas"
    assert by_title["ML Platform Engineer"]["location"] == "India, Singapore"
    assert by_title["Go Backend Engineer"]["source"] == "jobicy"
    assert by_title["Go Backend Engineer"]["location"] == "Europe"


def test_save_snapshot_is_idempotent_and_persists_tech_flag():
    engine = _memory_engine()
    job_snapshots.create(engine)
    pipeline_runs.create(engine)

    jobs = [
        {
            "id": "job-a",
            "title": "Python Engineer",
            "company": "Acme",
            "tags": "python",
            "description": "Build FastAPI services",
            "location": "Bengaluru, India",
            "is_remote": True,
            "source": "remoteok",
            "source_url": "https://remoteok.com/job-a",
            "is_tech_role": True,
        },
        {
            "id": "job-b",
            "title": "Administrative Assistant",
            "company": "OfficeCo",
            "tags": "golang",
            "description": "Schedule meetings",
            "location": "Berlin, Germany",
            "is_remote": False,
            "source": "arbeitnow",
            "source_url": "javascript:evil()",
            "is_tech_role": False,
        },
    ]

    snap = date(2026, 6, 19)
    first = save_snapshot(jobs, engine=engine, snapshot_date=snap)
    second = save_snapshot(jobs, engine=engine, snapshot_date=snap)
    assert first == 2
    assert second == 0

    with engine.connect() as conn:
        rows = {
            r["id"]: dict(r)
            for r in conn.execute(select(job_snapshots)).mappings().all()
        }
    assert rows["job-a"]["is_tech_role"] is True
    assert rows["job-a"]["location"] == "Bengaluru, India"
    assert rows["job-a"]["is_remote"] is True
    assert rows["job-b"]["is_tech_role"] is False
    assert rows["job-b"]["location"] == "Berlin, Germany"
    assert rows["job-b"]["is_remote"] is False
    assert rows["job-b"]["source_url"] is None
