from __future__ import annotations

import re
from html import unescape
from typing import Any
from urllib.parse import urlparse

TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")
MOJIBAKE_MARKERS = ("Ã", "Â", "â")


def repair_text(value: Any) -> Any:
    """Repair common UTF-8-decoded-as-CP1252 mojibake sequences."""
    if not isinstance(value, str):
        return value
    current = value
    for _ in range(3):
        if not any(marker in current for marker in MOJIBAKE_MARKERS):
            break
        try:
            repaired = current.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            break
        if repaired == current:
            break
        current = repaired
    return current


def strip_html(value: str | None, limit: int = 10_000) -> str:
    """Strip HTML tags, unescape HTML entities, repair mojibake, and trim."""
    if not value:
        return ""
    cleaned = unescape(TAG_RE.sub(" ", value))
    cleaned = repair_text(cleaned)
    cleaned = WHITESPACE_RE.sub(" ", cleaned).strip()
    return cleaned[:limit]


def sanitize_http_url(value: Any) -> str | None:
    """Allow strictly http:// or https:// URLs with a valid host; reject javascript:/data: etc."""
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not candidate:
        return None
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    return candidate
