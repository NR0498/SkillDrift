from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import psycopg

from skilldrift.config import get_settings
from skilldrift.db import initialize_databases
from skilldrift.skills import is_tech_role
from skilldrift.text import repair_text, sanitize_http_url


def migrate_jobs(connection: psycopg.Connection, jobs_db_path: Path) -> int:
    source = sqlite3.connect(str(jobs_db_path))
    source.row_factory = sqlite3.Row

    existing_cols = {
        row[1] for row in source.execute("PRAGMA table_info(job_snapshots)").fetchall()
    }
    has_location = "location" in existing_cols
    has_is_remote = "is_remote" in existing_cols
    loc_expr = "location" if has_location else "'' AS location"
    rem_expr = "is_remote" if has_is_remote else "1 AS is_remote"

    rows = source.execute(
        f"""
        SELECT id, title, company, tags, description,
               {loc_expr}, {rem_expr},
               snapshot_date, source, source_url, created_at
        FROM job_snapshots
        """
    ).fetchall()

    payload = []
    for row in rows:
        item = dict(row)
        item["title"] = repair_text(item["title"])
        item["company"] = repair_text(item["company"])
        item["tags"] = repair_text(item["tags"])
        item["description"] = repair_text(item["description"])
        item["location"] = repair_text(item.get("location") or "")
        item["is_remote"] = bool(item.get("is_remote", True))
        item["source_url"] = sanitize_http_url(item["source_url"])
        item["is_tech_role"] = is_tech_role(
            item["title"], item["tags"], item["description"]
        )
        payload.append(item)

    with connection.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO job_snapshots (
                id, title, company, tags, description,
                location, is_remote,
                snapshot_date, source, source_url, is_tech_role, created_at
            )
            VALUES (
                %(id)s, %(title)s, %(company)s, %(tags)s,
                %(description)s, %(location)s, %(is_remote)s,
                %(snapshot_date)s, %(source)s,
                %(source_url)s, %(is_tech_role)s, %(created_at)s
            )
            ON CONFLICT (id, snapshot_date) DO NOTHING
            """,
            payload,
        )

    source.close()
    return len(payload)


def migrate_trends(connection: psycopg.Connection, trends_db_path: Path) -> int:
    source = sqlite3.connect(str(trends_db_path))
    source.row_factory = sqlite3.Row

    rows = source.execute(
        """
        SELECT skill, drift, current_pct, snapshots,
               status, trend_json, computed_at
        FROM skill_trends
        """
    ).fetchall()

    with connection.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO skill_trends (
                skill, drift, current_pct, snapshots,
                status, trend_json, computed_at
            )
            VALUES (
                %(skill)s, %(drift)s, %(current_pct)s,
                %(snapshots)s, %(status)s, %(trend_json)s,
                %(computed_at)s
            )
            ON CONFLICT (skill) DO UPDATE SET
                drift = EXCLUDED.drift,
                current_pct = EXCLUDED.current_pct,
                snapshots = EXCLUDED.snapshots,
                status = EXCLUDED.status,
                trend_json = EXCLUDED.trend_json,
                computed_at = EXCLUDED.computed_at
            """,
            [dict(row) for row in rows],
        )

    source.close()
    return len(rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Migrate local SQLite data to Neon PostgreSQL.")
    parser.add_argument("--jobs-db", type=Path, default=Path("data/jobs.db"))
    parser.add_argument("--trends-db", type=Path, default=Path("data/trends.db"))
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    if not settings.database_url:
        raise RuntimeError(
            "DATABASE_URL is required. Add it to .env or set it in the environment."
        )

    initialize_databases(settings)

    with psycopg.connect(settings.database_url) as connection:
        jobs = migrate_jobs(connection, args.jobs_db)
        trends = migrate_trends(connection, args.trends_db)

        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM job_snapshots")
            destination_jobs = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM skill_trends")
            destination_trends = cursor.fetchone()[0]

    print(f"Processed job snapshots: {jobs}")
    print(f"Processed skill trends: {trends}")
    print(f"Neon job snapshots: {destination_jobs}")
    print(f"Neon skill trends: {destination_trends}")


if __name__ == "__main__":
    main()
