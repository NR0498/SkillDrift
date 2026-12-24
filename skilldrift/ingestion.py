from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from urllib3.util.retry import Retry

from skilldrift.config import Settings, get_settings
from skilldrift.db import get_jobs_engine, job_snapshots, pipeline_runs
from skilldrift.providers import RemoteOKProvider, build_providers
from skilldrift.skills import is_tech_role
from skilldrift.text import sanitize_http_url, strip_html

logger = logging.getLogger(__name__)


def _session() -> requests.Session:
    session = requests.Session()
    retries = Retry(
        total=3,
        connect=3,
        read=3,
        backoff_factor=0.8,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session.mount("https://", HTTPAdapter(max_retries=retries))
    session.mount("http://", HTTPAdapter(max_retries=retries))
    return session


def _plain_text(value: str | None, limit: int = 10_000) -> str:
    return strip_html(value, limit=limit)


def fetch_jobs(settings: Settings | None = None) -> list[dict[str, Any]]:
    """Backwards-compatible single-source fetch (RemoteOK)."""
    settings = settings or get_settings()
    with _session() as session:
        return RemoteOKProvider().fetch(session, settings)


def fetch_all_jobs(
    settings: Settings | None = None,
    provider_names: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Fetch jobs across all enabled providers with graceful partial-failure isolation."""
    settings = settings or get_settings()
    providers = build_providers(
        provider_names if provider_names is not None else settings.provider_list
    )
    if not providers:
        raise ValueError("No valid job providers are enabled.")

    all_jobs: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    errors: list[str] = []

    with _session() as session:
        for provider in providers:
            try:
                batch = provider.fetch(session, settings)
            except Exception as exc:
                msg = f"{provider.name}: {exc}"
                logger.warning("Job provider failed (continuing with others): %s", msg)
                errors.append(msg)
                continue
            for job in batch:
                if job["id"] in seen_ids:
                    continue
                seen_ids.add(job["id"])
                all_jobs.append(job)

    if not all_jobs and errors:
        raise RuntimeError(f"All job providers failed: {'; '.join(errors)}")

    logger.info(
        "Fetched %s deduplicated jobs across %s providers (%s failures)",
        len(all_jobs),
        len(providers),
        len(errors),
    )
    return all_jobs, errors


def _normalize_row(job: dict[str, Any], snapshot_date: date) -> dict[str, Any]:
    title = strip_html(job.get("title"), 500)
    company = strip_html(job.get("company"), 500)
    tags = strip_html(job.get("tags"), 1000)
    description = strip_html(job.get("description"), 10_000)
    raw_location = job.get("location")
    if isinstance(raw_location, list):
        location = strip_html(", ".join(str(x) for x in raw_location if x), 200)
    else:
        location = strip_html(str(raw_location or ""), 200)
    is_remote = bool(job.get("is_remote", True))
    if not location and is_remote:
        location = "Worldwide"
    tech_flag = (
        bool(job["is_tech_role"])
        if "is_tech_role" in job
        else is_tech_role(title, tags, description)
    )
    return {
        "id": job["id"],
        "title": title,
        "company": company,
        "tags": tags,
        "description": description,
        "location": location,
        "is_remote": is_remote,
        "snapshot_date": snapshot_date,
        "source": job.get("source", "remoteok"),
        "source_url": sanitize_http_url(job.get("source_url")),
        "is_tech_role": tech_flag,
    }


def save_snapshot(
    jobs: list[dict[str, Any]],
    engine: Engine | None = None,
    snapshot_date: date | None = None,
) -> int:
    engine = engine or get_jobs_engine()
    snapshot_date = snapshot_date or datetime.now(UTC).date()
    rows = [_normalize_row(job, snapshot_date) for job in jobs]
    if not rows:
        return 0

    dialect = engine.dialect.name
    with engine.begin() as connection:
        if dialect == "postgresql":
            statement = pg_insert(job_snapshots).values(rows)
            result = connection.execute(
                statement.on_conflict_do_nothing(index_elements=["id", "snapshot_date"])
            )
        elif dialect == "sqlite":
            statement = sqlite_insert(job_snapshots).values(rows)
            result = connection.execute(
                statement.on_conflict_do_nothing(index_elements=["id", "snapshot_date"])
            )
        else:
            result = connection.execute(job_snapshots.insert(), rows)
    saved = max(result.rowcount or 0, 0)
    logger.info("Saved %s new jobs for snapshot %s", saved, snapshot_date)
    return saved


def record_pipeline_run(
    *,
    stage: str,
    status: str,
    started_at: datetime,
    engine: Engine | None = None,
    jobs_fetched: int = 0,
    jobs_inserted: int = 0,
    skills_computed: int = 0,
    error_message: str | None = None,
) -> None:
    engine = engine or get_jobs_engine()
    try:
        with engine.begin() as connection:
            connection.execute(
                pipeline_runs.insert().values(
                    stage=stage,
                    status=status,
                    started_at=started_at,
                    finished_at=datetime.now(UTC),
                    jobs_fetched=jobs_fetched,
                    jobs_inserted=jobs_inserted,
                    skills_computed=skills_computed,
                    error_message=error_message,
                )
            )
    except Exception:
        logger.debug("Skipping pipeline_runs audit insert (table may not exist in test DB)")
