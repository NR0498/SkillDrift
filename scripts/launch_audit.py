from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.smoke_check import verify_deployment  # noqa: E402


def run_launch_audit(
    base_url: str,
    *,
    expect_production_lockdown: bool = True,
    require_zero_simulated: bool = True,
    min_snapshot_days: int = 7,
    strict_solr: bool = False,
    max_age_hours: float = 36.0,
    timeout: float = 15.0,
    session: Any | None = None,
) -> list[str]:
    """Comprehensive Milestone 8 pre-launch verification gate."""
    client = session or requests.Session()
    root = base_url.rstrip("/")

    failures = verify_deployment(
        root,
        max_age_hours=max_age_hours,
        strict_solr=strict_solr,
        require_zero_simulated=require_zero_simulated,
        timeout=timeout,
        session=client,
    )

    def _get(path: str, headers: dict[str, str] | None = None):
        kwargs: dict[str, Any] = {}
        if headers:
            kwargs["headers"] = headers
        if session is None:
            kwargs["timeout"] = timeout
        return client.get(f"{root}{path}", **kwargs)

    # 1. Production lockdown checks
    if expect_production_lockdown:
        for doc_path in ("/docs", "/redoc", "/openapi.json"):
            resp = _get(doc_path)
            if resp.status_code != 404:
                failures.append(
                    f"Expected {doc_path} to return 404 in production, got {resp.status_code}"
                )
        home = _get("/")
        if "strict-transport-security" not in {k.lower() for k in home.headers}:
            failures.append("GET / missing Strict-Transport-Security header in production")

    # 2. Caching, ETag/304 & GZip
    stats = _get("/stats")
    if stats.status_code == 200:
        etag = stats.headers.get("etag")
        if not etag:
            failures.append("GET /stats missing ETag header")
        else:
            not_mod = _get("/stats", headers={"If-None-Match": etag})
            if not_mod.status_code != 304:
                failures.append(
                    f"GET /stats with matching ETag returned {not_mod.status_code}, expected 304"
                )

        body = stats.json()
        if int(body.get("snapshot_count", 0)) < min_snapshot_days:
            days = body.get("snapshot_count", 0)
            failures.append(
                f"Only {days} snapshot days accumulated (need >= {min_snapshot_days})"
            )

    # 3. SEO & self-hosted static assets
    required_assets = (
        "/robots.txt",
        "/sitemap.xml",
        "/site.webmanifest",
        "/static/img/favicon.svg",
        "/static/js/main.js",
        "/static/fonts/public-sans.woff2",
        "/static/media/skilldrift-intro.webm",
        "/static/media/skilldrift-intro-poster.jpg",
    )
    for asset in required_assets:
        resp = _get(asset)
        if resp.status_code != 200:
            failures.append(f"Asset {asset} returned {resp.status_code}")
        elif asset.startswith("/static/fonts/"):
            cc = resp.headers.get("cache-control", "")
            if "immutable" not in cc:
                failures.append(f"Font {asset} missing immutable Cache-Control header")

    return failures


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run SkillDrift Milestone 8 pre-launch audit.")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--min-snapshot-days", type=int, default=7)
    parser.add_argument("--max-age-hours", type=float, default=36.0)
    parser.add_argument("--allow-dev-mode", action="store_true")
    parser.add_argument("--allow-simulated", action="store_true")
    parser.add_argument("--strict-solr", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    failures = run_launch_audit(
        args.base_url,
        expect_production_lockdown=not args.allow_dev_mode,
        require_zero_simulated=not args.allow_simulated,
        min_snapshot_days=args.min_snapshot_days,
        strict_solr=args.strict_solr,
        max_age_hours=args.max_age_hours,
    )
    if failures:
        for item in failures:
            print(f"[FAIL] {item}", file=sys.stderr)
        sys.exit(1)
    print(f"[OK] Milestone 8 launch audit passed for {args.base_url}")


if __name__ == "__main__":
    main()
