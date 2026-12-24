from __future__ import annotations

import logging

from skilldrift.config import Settings, get_settings

logger = logging.getLogger(__name__)


def init_sentry(settings: Settings | None = None) -> bool:
    """Initialize Sentry error tracking if SENTRY_DSN is configured and sentry-sdk is installed."""
    settings = settings or get_settings()
    if not settings.sentry_dsn:
        return False
    dsn = settings.sentry_dsn.get_secret_value().strip()
    if not dsn:
        return False

    try:
        import sentry_sdk
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed; skipping Sentry init")
        return False

    sentry_sdk.init(
        dsn=dsn,
        environment=settings.environment,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        send_default_pii=False,
    )
    logger.info("Sentry observability initialized for environment=%s", settings.environment)
    return True
