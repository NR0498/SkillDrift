from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError
from pydantic import SecretStr

from skilldrift.config import Settings
from skilldrift.storage import upload_run_summary


def test_upload_run_summary_creates_missing_bucket_and_uploads():
    fake_client = MagicMock()
    fake_client.head_bucket.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}}, "HeadBucket"
    )
    cfg = Settings(
        environment="development",
        s3_bucket="skilldrift-test-bucket",
        aws_endpoint_url="http://localhost:4566",
        aws_region="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key=SecretStr("test"),
    )

    with patch("skilldrift.storage.boto3.client", return_value=fake_client) as mock_ctor:
        uri = upload_run_summary({"skills_tracked": 26}, settings=cfg)

    assert uri is not None
    assert uri.startswith("s3://skilldrift-test-bucket/runs/")
    assert uri.endswith("/summary.json")
    fake_client.create_bucket.assert_called_once_with(Bucket="skilldrift-test-bucket")
    fake_client.put_object.assert_called_once()
    _, kwargs = mock_ctor.call_args
    assert kwargs["endpoint_url"] == "http://localhost:4566"


def test_upload_skips_when_bucket_unset():
    cfg = Settings(s3_bucket="")
    with patch("skilldrift.storage.boto3.client") as mock_ctor:
        assert upload_run_summary({"skills_tracked": 1}, settings=cfg) is None
    mock_ctor.assert_not_called()


def test_production_ignores_localstack_test_credentials():
    cfg = Settings(
        environment="production",
        s3_bucket="prod-bucket",
        aws_endpoint_url="http://localhost:4566",
        aws_access_key_id="test",
        aws_secret_access_key=SecretStr("test"),
    )
    assert cfg.effective_aws_endpoint_url is None
    assert cfg.effective_aws_access_key_id is None
    assert cfg.effective_aws_secret_access_key is None
