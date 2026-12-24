from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.exceptions import ClientError

from skilldrift.config import Settings, get_settings

logger = logging.getLogger(__name__)


def upload_run_summary(summary: dict[str, Any], settings: Settings | None = None) -> str | None:
    settings = settings or get_settings()
    if not settings.s3_bucket:
        logger.info("S3_BUCKET is not configured; skipping run summary upload")
        return None

    client_kwargs: dict[str, Any] = {
        "region_name": settings.aws_region,
    }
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

    client = boto3.client("s3", **client_kwargs)
    try:
        client.head_bucket(Bucket=settings.s3_bucket)
    except ClientError:
        create_args: dict[str, Any] = {"Bucket": settings.s3_bucket}
        if not endpoint_url and settings.aws_region != "us-east-1":
            create_args["CreateBucketConfiguration"] = {"LocationConstraint": settings.aws_region}
        client.create_bucket(**create_args)

    now = datetime.now(UTC)
    key = f"runs/{now:%Y/%m/%d}/{now:%H%M%S}-{now.microsecond:06d}/summary.json"
    client.put_object(
        Bucket=settings.s3_bucket,
        Key=key,
        Body=json.dumps(summary, indent=2).encode(),
        ContentType="application/json",
    )
    uri = f"s3://{settings.s3_bucket}/{key}"
    logger.info("Uploaded run summary to %s", uri)
    return uri
