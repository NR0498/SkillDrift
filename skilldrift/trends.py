from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, select
from sqlalchemy.engine import Engine

from skilldrift.config import Settings, get_settings
from skilldrift.db import (
    get_jobs_engine,
    get_trends_engine,
    job_snapshots,
    skill_daily_metrics,
    skill_trends,
)
from skilldrift.ingestion import record_pipeline_run
from skilldrift.skills import SKILLS, SKILLS_IGNORING_UPSTREAM_TAGS, pattern_for
from skilldrift.storage import upload_run_summary

logger = logging.getLogger(__name__)
LOW_SAMPLE_MIN_JOBS = 200
LOW_SAMPLE_MIN_MENTIONS = 5


def _status(drift: float, threshold: float) -> str:
    if drift > threshold:
        return "rising"
    if drift < -threshold:
        return "declining"
    return "stable"


def compute_linear_slope(values: list[float]) -> float:
    """Compute Ordinary Least Squares slope per snapshot step."""
    n = len(values)
    if n < 2:
        return 0.0
    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n
    numerator = sum((idx - x_mean) * (val - y_mean) for idx, val in enumerate(values))
    denominator = sum((idx - x_mean) ** 2 for idx in range(n))
    if denominator == 0:
        return 0.0
    return round(numerator / denominator, 4)


def _iter_window_chunks(
    jobs_engine: Engine,
    window_days: int,
    include_simulated: bool,
    tech_only: bool,
    chunk_size: int = 5000,
) -> Iterator[list[dict[str, Any]]]:
    """Stream bounded-window snapshot rows in chunks to avoid loading unbounded history."""
    with jobs_engine.connect() as conn:
        latest_date = conn.execute(select(func.max(job_snapshots.c.snapshot_date))).scalar_one()
        if latest_date is None:
            return
        if isinstance(latest_date, str):
            latest_date = date.fromisoformat(latest_date)
        cutoff = latest_date - timedelta(days=max(window_days - 1, 0))

        conditions = [job_snapshots.c.snapshot_date >= cutoff]
        if not include_simulated:
            conditions.append(~job_snapshots.c.source.like("%:simulated"))
        if tech_only:
            conditions.append(job_snapshots.c.is_tech_role.is_(True))

        stmt = select(
            job_snapshots.c.id,
            job_snapshots.c.title,
            job_snapshots.c.tags,
            job_snapshots.c.description,
            job_snapshots.c.snapshot_date,
            job_snapshots.c.source,
        ).where(and_(*conditions))

        result = conn.execution_options(stream_results=True).execute(stmt)
        while True:
            batch = result.mappings().fetchmany(chunk_size)
            if not batch:
                break
            yield [
                {
                    "id": str(row["id"] or ""),
                    "title": str(row["title"] or ""),
                    "tags": str(row["tags"] or ""),
                    "description": str(row["description"] or ""),
                    "snapshot_date": str(row["snapshot_date"]),
                    "is_simulated": str(row["source"] or "").endswith(":simulated"),
                }
                for row in batch
            ]


def _write_results(
    results: list[dict[str, Any]],
    daily_rows: list[dict[str, Any]],
    engine: Engine,
    computed_at: datetime,
) -> None:
    trend_rows = [
        {
            "skill": result["skill"],
            "drift": result["drift"],
            "slope_per_day": result["slope_per_day"],
            "current_pct": result["current_pct"],
            "snapshots": result["snapshots"],
            "sample_size": result["sample_size"],
            "window_days": result["window_days"],
            "contains_simulated": result["contains_simulated"],
            "low_sample_warning": result["low_sample_warning"],
            "status": result["status"],
            "trend_json": json.dumps(result["trend"]),
            "computed_at": computed_at,
        }
        for result in results
    ]
    with engine.begin() as connection:
        connection.execute(delete(skill_trends))
        if trend_rows:
            connection.execute(skill_trends.insert(), trend_rows)
        try:
            connection.execute(delete(skill_daily_metrics))
            if daily_rows:
                connection.execute(skill_daily_metrics.insert(), daily_rows)
        except Exception:
            logger.debug("Skipping skill_daily_metrics write (table may not exist in legacy DB)")


def run_trend_engine(
    threshold: float = 0.3,
    jobs_engine: Engine | None = None,
    trends_engine: Engine | None = None,
    upload_summary: bool = True,
    window_days: int | None = None,
    include_simulated: bool = False,
    tech_only: bool = True,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    # Imported lazily so the FastAPI/Vercel runtime does not need Java, pandas, or PySpark.
    import pandas as pd
    from pyspark.sql import SparkSession
    from pyspark.sql import functions as F
    from pyspark.sql.types import BooleanType, StringType, StructField, StructType

    settings = settings or get_settings()
    window_days = max(1, min(window_days or settings.trend_window_days, 365))
    jobs_engine = jobs_engine or get_jobs_engine(settings)
    trends_engine = trends_engine or get_trends_engine(settings)
    started_at = datetime.now(UTC)

    schema = StructType(
        [
            StructField("id", StringType(), False),
            StructField("title", StringType(), False),
            StructField("tags", StringType(), False),
            StructField("description", StringType(), False),
            StructField("snapshot_date", StringType(), False),
            StructField("is_simulated", BooleanType(), False),
        ]
    )

    try:
        chunks = list(
            _iter_window_chunks(
                jobs_engine=jobs_engine,
                window_days=window_days,
                include_simulated=include_simulated,
                tech_only=tech_only,
            )
        )
        if not chunks:
            raise RuntimeError(
                "No eligible job snapshots found for trend calculation. "
                "Run ingest.py first (or pass --include-simulated for local demo history)."
            )

        has_simulated = any(item["is_simulated"] for chunk in chunks for item in chunk)

        spark = (
            SparkSession.builder.appName("SkillDrift")
            .master("local[2]")
            .config("spark.driver.memory", "2g")
            .config("spark.sql.shuffle.partitions", "2")
            .config("spark.sql.session.timeZone", "UTC")
            .config("spark.sql.execution.arrow.pyspark.enabled", "true")
            .config("spark.ui.showConsoleProgress", "false")
            .getOrCreate()
        )
        spark.sparkContext.setLogLevel("ERROR")
        try:
            frame = None
            for chunk in chunks:
                part_df = spark.createDataFrame(pd.DataFrame(chunk), schema=schema)
                frame = part_df if frame is None else frame.unionByName(part_df)

            full_text = F.concat_ws(
                " ",
                F.coalesce(F.col("title"), F.lit("")),
                F.coalesce(F.col("tags"), F.lit("")),
                F.coalesce(F.col("description"), F.lit("")),
            )
            no_tag_text = F.concat_ws(
                " ",
                F.coalesce(F.col("title"), F.lit("")),
                F.coalesce(F.col("description"), F.lit("")),
            )

            aliases = {skill: f"skill_{index}" for index, skill in enumerate(SKILLS)}
            aggregations = [
                F.countDistinct(F.col("id")).alias("total_jobs"),
                F.max(F.col("is_simulated").cast("int")).alias("day_simulated"),
            ]
            for skill, alias in aliases.items():
                ignore_tags = skill in SKILLS_IGNORING_UPSTREAM_TAGS
                target_col = no_tag_text if ignore_tags else full_text
                aggregations.append(
                    F.countDistinct(
                        F.when(target_col.rlike(pattern_for(skill)), F.col("id"))
                    ).alias(alias)
                )

            rows = (
                frame.groupBy("snapshot_date")
                .agg(*aggregations)
                .orderBy("snapshot_date")
                .collect()
            )
        finally:
            spark.stop()

        computed_at = datetime.now(UTC)
        results: list[dict[str, Any]] = []
        daily_rows: list[dict[str, Any]] = []

        for skill, alias in aliases.items():
            trend: list[dict[str, Any]] = []
            pct_series: list[float] = []
            latest_mentions = 0
            latest_total = 0

            for row in rows:
                total_jobs = max(int(row["total_jobs"]), 1)
                mentions = int(row[alias])
                pct = round(mentions / total_jobs * 100.0, 2)
                snap_str = str(row["snapshot_date"])
                trend.append(
                    {
                        "date": snap_str,
                        "pct": pct,
                        "mentions": mentions,
                        "total_jobs": total_jobs,
                    }
                )
                pct_series.append(pct)
                latest_mentions = mentions
                latest_total = total_jobs
                daily_rows.append(
                    {
                        "skill": skill,
                        "snapshot_date": date.fromisoformat(snap_str),
                        "mention_count": mentions,
                        "total_jobs": total_jobs,
                        "demand_pct": pct,
                        "is_simulated": bool(row["day_simulated"]),
                    }
                )

            drift = round(pct_series[-1] - pct_series[0], 2) if len(pct_series) > 1 else 0.0
            slope_per_day = compute_linear_slope(pct_series)
            low_sample = (
                latest_total < LOW_SAMPLE_MIN_JOBS or latest_mentions < LOW_SAMPLE_MIN_MENTIONS
            )
            status_val = _status(drift, threshold)
            results.append(
                {
                    "skill": skill,
                    "drift": drift,
                    "slope_per_day": slope_per_day,
                    "current_pct": pct_series[-1],
                    "snapshots": len(trend),
                    "sample_size": latest_total,
                    "window_days": window_days,
                    "contains_simulated": has_simulated,
                    "low_sample_warning": low_sample,
                    "status": status_val,
                    "trend": trend,
                    "computed_at": computed_at,
                }
            )
            logger.info(
                "%-16s drift=%+.2f slope=%+.4f/d pct=%.2f%% status=%s",
                skill,
                drift,
                slope_per_day,
                pct_series[-1],
                status_val,
            )

        _write_results(results, daily_rows, trends_engine, computed_at)
        record_pipeline_run(
            stage="trends",
            status="success",
            started_at=started_at,
            engine=jobs_engine,
            skills_computed=len(results),
        )

        if upload_summary and settings.s3_bucket:
            summary = {
                "computed_at": computed_at.isoformat(),
                "window_days": window_days,
                "contains_simulated": has_simulated,
                "skills_tracked": len(results),
                "rising": [row["skill"] for row in results if row["status"] == "rising"],
                "declining": [row["skill"] for row in results if row["status"] == "declining"],
            }
            try:
                upload_run_summary(summary, settings=settings)
            except Exception:
                logger.exception("S3 summary upload failed; trend results are still available")

        return results
    except Exception as exc:
        record_pipeline_run(
            stage="trends",
            status="failed",
            started_at=started_at,
            engine=jobs_engine,
            error_message=str(exc),
        )
        raise
