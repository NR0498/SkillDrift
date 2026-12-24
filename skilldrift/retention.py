from __future__ import annotations

import io
import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError
from sqlalchemy import delete, select
from sqlalchemy.engine import Engine

from skilldrift.config import Settings, get_settings
from skilldrift.db import get_jobs_engine, job_snapshots
from skilldrift.ingestion import record_pipeline_run

logger = logging.getLogger(__name__)


def _s3_client(settings: Settings):
    client_kwargs: dict[str, Any] = {"region_name": settings.aws_region}
    endpoint_url = settings.effective_aws_endpoint_url
    if endpoint_url:
        client_kwargs["endpoint_url"] = endpoint_url
    access_key = settings.effective_aws_access_key_id
    secret_key = settings.effective_aws_secret_access_key
    if access_key and secret_key:
        client_kwargs["aws_access_key_id"] = access_key
        client_kwargs["aws_secret_access_key"] = secret_key
    if settings.aws_session_token:
        token = settings.aws_session_token.get_secret_value()
        if token:
            client_kwargs["aws_session_token"] = token
    return boto3.client("s3", **client_kwargs)


def _upload_parquet_bytes(
    payload: bytes,
    cutoff: date,
    settings: Settings,
    s3_client: Any | None = None,
) -> str:
    if not settings.s3_bucket:
        raise RuntimeError("S3_BUCKET must be configured before pruning archived snapshots.")
    client = s3_client or _s3_client(settings)
    try:
        client.head_bucket(Bucket=settings.s3_bucket)
    except ClientError:
        create_args: dict[str, Any] = {"Bucket": settings.s3_bucket}
        if not settings.effective_aws_endpoint_url and settings.aws_region != "us-east-1":
            create_args["CreateBucketConfiguration"] = {
                "LocationConstraint": settings.aws_region
            }
        client.create_bucket(**create_args)

    now = datetime.now(UTC)
    key = f"archives/job_snapshots/before-{cutoff.isoformat()}/{now:%Y%m%dT%H%M%SZ}.parquet"
    client.put_object(
        Bucket=settings.s3_bucket,
        Key=key,
        Body=payload,
        ContentType="application/octet-stream",
    )
    return f"s3://{settings.s3_bucket}/{key}"


def archive_and_prune_snapshots(
    *,
    retention_days: int | None = None,
    dry_run: bool = False,
    local_archive_dir: Path | None = None,
    reference_date: date | None = None,
    engine: Engine | None = None,
    settings: Settings | None = None,
    s3_client: Any | None = None,
) -> dict[str, Any]:
    """Archive job_snapshots older than retention_days to Parquet, then prune safely.

    Never deletes rows until the archive artifact is durably written.
    skill_daily_metrics and skill_trends are preserved indefinitely.
    """
    import pandas as pd

    settings = settings or get_settings()
    days = retention_days if retention_days is not None else settings.retention_days
    if days < 7:
        raise ValueError("retention_days must be at least 7 to protect recent trend windows.")

    engine = engine or get_jobs_engine(settings)
    today = reference_date or datetime.now(UTC).date()
    cutoff = today - timedelta(days=days)
    started_at = datetime.now(UTC)

    try:
        with engine.connect() as conn:
            rows = (
                conn.execute(
                    select(job_snapshots).where(job_snapshots.c.snapshot_date < cutoff)
                )
                .mappings()
                .all()
            )

        if not rows:
            logger.info("No job_snapshots older than %s to archive", cutoff.isoformat())
            record_pipeline_run(
                stage="retention",
                status="success",
                started_at=started_at,
                engine=engine,
                jobs_fetched=0,
                jobs_inserted=0,
            )
            return {
                "cutoff_date": cutoff.isoformat(),
                "archived_rows": 0,
                "deleted_rows": 0,
                "archive_uri": None,
                "dry_run": dry_run,
            }

        records = [
            {
                key: (val.isoformat() if isinstance(val, (date, datetime)) else val)
                for key, val in dict(row).items()
            }
            for row in rows
        ]
        buffer = io.BytesIO()
        pd.DataFrame(records).to_parquet(buffer, index=False)
        parquet_bytes = buffer.getvalue()

        archive_uri: str | None = None
        if local_archive_dir is not None:
            local_archive_dir.mkdir(parents=True, exist_ok=True)
            out_path = local_archive_dir / f"job_snapshots_before_{cutoff.isoformat()}.parquet"
            out_path.write_bytes(parquet_bytes)
            archive_uri = str(out_path)
        elif not dry_run:
            archive_uri = _upload_parquet_bytes(
                parquet_bytes, cutoff=cutoff, settings=settings, s3_client=s3_client
            )

        deleted = 0
        if not dry_run:
            with engine.begin() as conn:
                result = conn.execute(
                    delete(job_snapshots).where(job_snapshots.c.snapshot_date < cutoff)
                )
                deleted = max(result.rowcount or 0, 0)

        record_pipeline_run(
            stage="retention",
            status="dry_run" if dry_run else "success",
            started_at=started_at,
            engine=engine,
            jobs_fetched=len(records),
            jobs_inserted=deleted,
        )
        logger.info(
            "Retention complete cutoff=%s archived=%s deleted=%s dry_run=%s uri=%s",
            cutoff.isoformat(),
            len(records),
            deleted,
            dry_run,
            archive_uri,
        )
        return {
            "cutoff_date": cutoff.isoformat(),
            "archived_rows": len(records),
            "deleted_rows": deleted,
            "archive_uri": archive_uri,
            "dry_run": dry_run,
        }
    except Exception as exc:
        record_pipeline_run(
            stage="retention",
            status="failed",
            started_at=started_at,
            engine=engine,
            error_message=str(exc),
        )
        raise
