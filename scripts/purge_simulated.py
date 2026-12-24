from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.engine import Engine

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from skilldrift.config import Settings, get_settings  # noqa: E402
from skilldrift.db import (  # noqa: E402
    get_jobs_engine,
    get_trends_engine,
    job_snapshots,
    skill_daily_metrics,
)


def inspect_simulated_counts(
    jobs_engine: Engine,
    trends_engine: Engine | None = None,
) -> dict[str, int]:
    trends_engine = trends_engine or jobs_engine
    with jobs_engine.connect() as conn:
        total_jobs = conn.execute(select(func.count()).select_from(job_snapshots)).scalar_one()
        sim_jobs = conn.execute(
            select(func.count())
            .select_from(job_snapshots)
            .where(job_snapshots.c.source.like("%:simulated"))
        ).scalar_one()
        real_days = conn.execute(
            select(func.count(func.distinct(job_snapshots.c.snapshot_date))).where(
                ~job_snapshots.c.source.like("%:simulated")
            )
        ).scalar_one()

    sim_metrics = 0
    try:
        with trends_engine.connect() as conn:
            sim_metrics = conn.execute(
                select(func.count())
                .select_from(skill_daily_metrics)
                .where(skill_daily_metrics.c.is_simulated.is_(True))
            ).scalar_one()
    except Exception:
        sim_metrics = 0

    return {
        "total_jobs": int(total_jobs),
        "simulated_jobs": int(sim_jobs),
        "real_jobs": int(total_jobs - sim_jobs),
        "real_snapshot_days": int(real_days),
        "simulated_daily_metrics": int(sim_metrics),
    }


def purge_simulated_data(
    *,
    dry_run: bool = True,
    jobs_engine: Engine | None = None,
    trends_engine: Engine | None = None,
    settings: Settings | None = None,
) -> dict[str, int | bool]:
    settings = settings or get_settings()
    jobs_engine = jobs_engine or get_jobs_engine(settings)
    trends_engine = trends_engine or get_trends_engine(settings)

    before = inspect_simulated_counts(jobs_engine, trends_engine)
    deleted_jobs = 0
    deleted_metrics = 0

    if not dry_run:
        with jobs_engine.begin() as conn:
            res = conn.execute(
                delete(job_snapshots).where(job_snapshots.c.source.like("%:simulated"))
            )
            deleted_jobs = max(res.rowcount or 0, 0)
        try:
            with trends_engine.begin() as conn:
                res_m = conn.execute(
                    delete(skill_daily_metrics).where(skill_daily_metrics.c.is_simulated.is_(True))
                )
                deleted_metrics = max(res_m.rowcount or 0, 0)
        except Exception:
            deleted_metrics = 0

    after = inspect_simulated_counts(jobs_engine, trends_engine)
    return {
        "dry_run": dry_run,
        "before_simulated_jobs": before["simulated_jobs"],
        "deleted_jobs": deleted_jobs,
        "deleted_daily_metrics": deleted_metrics,
        "remaining_simulated_jobs": after["simulated_jobs"],
        "remaining_real_jobs": after["real_jobs"],
        "real_snapshot_days": after["real_snapshot_days"],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect or purge :simulated rows before production launch (M8-1)."
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Actually delete simulated rows (default is dry-run).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = purge_simulated_data(dry_run=not args.confirm)
    mode = "PURGE" if args.confirm else "DRY-RUN"
    print(
        f"[{mode}] before_simulated={result['before_simulated_jobs']} "
        f"deleted_jobs={result['deleted_jobs']} "
        f"deleted_metrics={result['deleted_daily_metrics']} "
        f"remaining_simulated={result['remaining_simulated_jobs']} "
        f"remaining_real={result['remaining_real_jobs']} "
        f"real_days={result['real_snapshot_days']}"
    )
    if args.confirm and result["remaining_simulated_jobs"] != 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
