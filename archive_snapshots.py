from __future__ import annotations

import argparse
from pathlib import Path

from skilldrift.config import get_settings
from skilldrift.logging import configure_logging
from skilldrift.observability import init_sentry
from skilldrift.retention import archive_and_prune_snapshots


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Archive job_snapshots older than N days to Parquet and prune safely."
    )
    parser.add_argument("--retention-days", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--local-dir", type=Path, default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.use_json_logs)
    init_sentry(settings)
    summary = archive_and_prune_snapshots(
        retention_days=args.retention_days,
        dry_run=args.dry_run,
        local_archive_dir=args.local_dir,
        settings=settings,
    )
    print(
        f"[Retention] cutoff={summary['cutoff_date']} archived={summary['archived_rows']} "
        f"deleted={summary['deleted_rows']} dry_run={summary['dry_run']} "
        f"uri={summary['archive_uri']}"
    )


if __name__ == "__main__":
    main()
