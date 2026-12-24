from __future__ import annotations

import argparse
from datetime import UTC, datetime

from skilldrift.config import get_settings
from skilldrift.db import initialize_databases
from skilldrift.ingestion import fetch_all_jobs, record_pipeline_run, save_snapshot
from skilldrift.logging import configure_logging
from skilldrift.observability import init_sentry


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ingest daily job postings into SkillDrift.")
    parser.add_argument(
        "--providers",
        type=str,
        default=None,
        help="Comma-separated job providers (default: ENABLED_PROVIDERS env var).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.use_json_logs)
    init_sentry(settings)
    if not settings.is_production:
        initialize_databases(settings)

    started_at = datetime.now(UTC)
    provider_names = (
        [p.strip().lower() for p in args.providers.split(",") if p.strip()]
        if args.providers
        else None
    )
    try:
        jobs, errors = fetch_all_jobs(settings=settings, provider_names=provider_names)
        saved = save_snapshot(jobs)
        status = "partial" if errors else "success"
        record_pipeline_run(
            stage="ingest",
            status=status,
            started_at=started_at,
            jobs_fetched=len(jobs),
            jobs_inserted=saved,
            error_message="; ".join(errors) if errors else None,
        )
        print(f"[Ingest] fetched={len(jobs)} inserted={saved} status={status}")
    except Exception as exc:
        record_pipeline_run(
            stage="ingest",
            status="failed",
            started_at=started_at,
            error_message=str(exc),
        )
        raise


if __name__ == "__main__":
    main()
