from __future__ import annotations

import argparse
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pysolr
from sqlalchemy import desc, func, select
from sqlalchemy.engine import Engine

from skilldrift.config import Settings, get_settings
from skilldrift.db import get_jobs_engine, initialize_databases, job_snapshots
from skilldrift.logging import configure_logging
from skilldrift.observability import init_sentry
from skilldrift.text import repair_text, sanitize_http_url

logger = logging.getLogger(__name__)


def _solr_auth(settings: Settings) -> tuple[str, str] | None:
    if settings.solr_username and settings.solr_password:
        pwd = settings.solr_password.get_secret_value()
        if pwd:
            return (settings.solr_username, pwd)
    return None


def build_deduplicated_documents(engine: Engine) -> list[dict[str, Any]]:
    """Collapse multi-day snapshots into one latest Solr document per unique job ID."""
    bounds = (
        select(
            job_snapshots.c.id.label("job_id"),
            func.min(job_snapshots.c.snapshot_date).label("first_seen_date"),
            func.max(job_snapshots.c.snapshot_date).label("last_seen_date"),
        )
        .group_by(job_snapshots.c.id)
        .subquery()
    )
    stmt = (
        select(
            job_snapshots.c.id,
            job_snapshots.c.title,
            job_snapshots.c.company,
            job_snapshots.c.tags,
            job_snapshots.c.description,
            job_snapshots.c.location,
            job_snapshots.c.is_remote,
            job_snapshots.c.snapshot_date,
            job_snapshots.c.source,
            job_snapshots.c.source_url,
            bounds.c.first_seen_date,
            bounds.c.last_seen_date,
        )
        .join(
            bounds,
            (job_snapshots.c.id == bounds.c.job_id)
            & (job_snapshots.c.snapshot_date == bounds.c.last_seen_date),
        )
        .order_by(desc(bounds.c.last_seen_date))
    )

    docs: list[dict[str, Any]] = []
    with engine.connect() as connection:
        for row in connection.execute(stmt).mappings():
            docs.append(
                {
                    "id": row["id"],
                    "title": repair_text(row["title"]),
                    "company": repair_text(row["company"]),
                    "tags": repair_text(row["tags"]),
                    "description": repair_text(row["description"]),
                    "location": repair_text(row["location"] or ""),
                    "is_remote": bool(row["is_remote"]),
                    "snapshot_date": str(row["snapshot_date"]),
                    "first_seen_date": str(row["first_seen_date"]),
                    "last_seen_date": str(row["last_seen_date"]),
                    "source": row["source"],
                    "source_url": sanitize_http_url(row["source_url"]),
                }
            )
    return docs


def index_jobs(
    batch_size: int = 500,
    retention_days: int | None = None,
    settings: Settings | None = None,
    engine: Engine | None = None,
    solr_client: Any | None = None,
) -> int:
    settings = settings or get_settings()
    solr_url = (settings.solr_url or "").strip()
    if solr_client is None and not solr_url:
        # Apache Solr is optional: the API serves search from the PostgreSQL
        # full-text fallback when no index is configured, so an unset SOLR_URL
        # skips indexing instead of failing the entire pipeline run.
        print(
            "[Solr] skipped: SOLR_URL is not configured. "
            "Search uses the database full-text fallback."
        )
        return 0
    if solr_client is None and not solr_url.lower().startswith(("http://", "https://")):
        raise ValueError(
            f"SOLR_URL must be an absolute http:// or https:// URL, got {solr_url!r}"
        )
    engine = engine or get_jobs_engine(settings)
    retention_days = (
        retention_days if retention_days is not None else settings.solr_retention_days
    )
    solr = solr_client or pysolr.Solr(
        solr_url,
        always_commit=False,
        timeout=30,
        auth=_solr_auth(settings),
    )

    docs = build_deduplicated_documents(engine)
    indexed = 0
    for start in range(0, len(docs), batch_size):
        batch = docs[start : start + batch_size]
        solr.add(batch, commit=False)
        indexed += len(batch)

    if retention_days > 0:
        cutoff = (datetime.now(UTC).date() - timedelta(days=retention_days)).isoformat()
        try:
            solr.delete(q=f"last_seen_date:[* TO {cutoff}]", commit=False)
        except Exception as exc:
            logger.warning("Solr stale-document prune failed: %s", exc)

    solr.commit()
    logger.info("Indexed %s deduplicated documents", indexed)
    return indexed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Index deduplicated jobs into Apache Solr.")
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--retention-days", type=int, default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.use_json_logs)
    init_sentry(settings)
    if not settings.is_production:
        initialize_databases(settings)
    count = index_jobs(batch_size=args.batch_size, retention_days=args.retention_days)
    print(f"[Solr] indexed={count}")


if __name__ == "__main__":
    main()
