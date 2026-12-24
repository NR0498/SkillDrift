from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime
from typing import Any

import requests


def verify_deployment(
    base_url: str,
    *,
    max_age_hours: float = 36.0,
    strict_solr: bool = False,
    require_zero_simulated: bool = False,
    timeout: float = 15.0,
    session: Any | None = None,
) -> list[str]:
    """Run post-deploy / uptime verification checks and return a list of failure messages."""
    client = session or requests.Session()
    root = base_url.rstrip("/")
    failures: list[str] = []

    def _get(path: str):
        return client.get(f"{root}{path}", timeout=timeout)

    # 1. Landing page & security headers
    home = _get("/")
    if home.status_code != 200:
        failures.append(f"GET / returned {home.status_code}")
    for header in ("content-security-policy", "x-content-type-options", "x-frame-options"):
        if header not in {k.lower() for k in home.headers}:
            failures.append(f"GET / missing security header '{header}'")

    # 2. Health endpoint
    health = _get("/health")
    if health.status_code != 200:
        failures.append(f"GET /health returned {health.status_code}")
    else:
        h_json = health.json()
        if h_json.get("database") != "ok":
            failures.append(f"Database unhealthy: {h_json}")
        if strict_solr and h_json.get("solr") != "ok":
            failures.append(f"Solr unavailable under --strict-solr: {h_json}")
        if h_json.get("status") not in {"ok", "degraded"}:
            failures.append(f"Unexpected health status: {h_json.get('status')}")
        if "x-request-id" not in {k.lower() for k in health.headers}:
            failures.append("GET /health missing X-Request-ID header")

    # 3. Stats & freshness
    stats = _get("/stats")
    if stats.status_code != 200:
        failures.append(f"GET /stats returned {stats.status_code}")
    else:
        s_json = stats.json()
        if require_zero_simulated and int(s_json.get("simulated_records", 0)) > 0:
            failures.append(
                f"Production contains {s_json['simulated_records']} simulated records"
            )
        latest = s_json.get("latest_snapshot")
        if not latest:
            failures.append("GET /stats missing latest_snapshot")
        else:
            latest_dt = datetime.combine(
                date.fromisoformat(str(latest)[:10]),
                datetime.min.time(),
                tzinfo=UTC,
            )
            age_hours = (datetime.now(UTC) - latest_dt).total_seconds() / 3600.0
            if age_hours > max_age_hours + 24.0:
                failures.append(
                    f"Latest snapshot {latest} is stale ({age_hours:.1f}h > {max_age_hours}h)"
                )

    # 4. Trending & search
    trending = _get("/skills/trending?direction=all&limit=10")
    if trending.status_code != 200:
        failures.append(f"GET /skills/trending returned {trending.status_code}")
    elif not isinstance(trending.json(), list) or not trending.json():
        failures.append("GET /skills/trending returned empty list")

    search = _get("/search?q=python&limit=5")
    if search.status_code != 200:
        failures.append(f"GET /search returned {search.status_code}")
    elif "items" not in search.json():
        failures.append("GET /search payload missing items")

    return failures


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify a live SkillDrift deployment.")
    parser.add_argument("--base-url", required=True, help="Base URL, e.g. https://skilldrift.vercel.app")
    parser.add_argument("--max-age-hours", type=float, default=36.0)
    parser.add_argument("--strict-solr", action="store_true")
    parser.add_argument("--require-zero-simulated", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    failures = verify_deployment(
        args.base_url,
        max_age_hours=args.max_age_hours,
        strict_solr=args.strict_solr,
        require_zero_simulated=args.require_zero_simulated,
    )
    if failures:
        for item in failures:
            print(f"[FAIL] {item}", file=sys.stderr)
        sys.exit(1)
    print(f"[OK] Smoke check passed for {args.base_url}")


if __name__ == "__main__":
    main()
