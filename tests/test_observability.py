import json
import logging
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from pydantic import SecretStr

from skilldrift.api_app import create_app, get_repository, get_search
from skilldrift.config import Settings
from skilldrift.logging import JsonFormatter, configure_logging, request_id_var
from skilldrift.observability import init_sentry
from tests.test_api import FakeRepository, FakeSearch


def test_json_formatter_includes_request_id_and_extra_fields():
    formatter = JsonFormatter()
    token = request_id_var.set("req-abc-123")
    try:
        record = logging.LogRecord(
            name="skilldrift.api_app",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="http_request",
            args=(),
            exc_info=None,
        )
        record.method = "GET"
        record.path = "/health"
        record.status_code = 200
        record.duration_ms = 4.2
        rendered = formatter.format(record)
        data = json.loads(rendered)
        assert data["request_id"] == "req-abc-123"
        assert data["method"] == "GET"
        assert data["path"] == "/health"
        assert data["status_code"] == 200
        assert data["duration_ms"] == 4.2
        assert data["level"] == "INFO"
    finally:
        request_id_var.reset(token)


def test_configure_logging_modes():
    configure_logging("INFO", json_logs=True)
    root = logging.getLogger()
    assert isinstance(root.handlers[0].formatter, JsonFormatter)

    configure_logging("DEBUG", json_logs=False)
    assert not isinstance(root.handlers[0].formatter, JsonFormatter)


def test_api_echoes_safe_request_id_and_replaces_invalid():
    cfg = Settings(environment="development", log_format="json", rate_limit_enabled=False)
    test_app = create_app(cfg)
    test_app.dependency_overrides[get_repository] = FakeRepository
    test_app.dependency_overrides[get_search] = FakeSearch
    try:
        with TestClient(test_app) as client:
            r1 = client.get("/health", headers={"X-Request-ID": "trace-42"})
            assert r1.status_code == 200
            assert r1.headers["x-request-id"] == "trace-42"

            r2 = client.get("/health", headers={"X-Request-ID": "bad id with spaces\r\n"})
            assert r2.status_code == 200
            assert len(r2.headers["x-request-id"]) == 32
    finally:
        test_app.dependency_overrides.clear()


def test_init_sentry_noop_and_configured(monkeypatch):
    assert init_sentry(Settings(sentry_dsn=None)) is False

    fake_sentry = SimpleNamespace(init=MagicMock())
    monkeypatch.setitem(sys.modules, "sentry_sdk", fake_sentry)
    cfg = Settings(
        environment="production",
        sentry_dsn=SecretStr("https://public@example.ingest.sentry.io/1"),
        sentry_traces_sample_rate=0.25,
    )
    assert init_sentry(cfg) is True
    fake_sentry.init.assert_called_once()
