from __future__ import annotations

import argparse
import asyncio
import math
import sys
import time
from dataclasses import dataclass

import httpx

DEFAULT_ENDPOINTS = (
    "/",
    "/stats",
    "/skills/trending?direction=all&limit=100",
    "/skills/python",
    "/search?q=python&limit=20&offset=0",
)


@dataclass
class LoadSummary:
    total_requests: int
    success_count: int
    client_error_count: int
    server_error_count: int
    duration_seconds: float
    rps: float
    p50_ms: float
    p95_ms: float
    p99_ms: float


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(len(sorted_values) - 1, max(0, math.ceil(pct / 100.0 * len(sorted_values)) - 1))
    return round(sorted_values[idx], 2)


async def run_load_smoke(
    base_url: str,
    *,
    concurrency: int = 20,
    duration_seconds: float = 15.0,
    think_ms: float = 200.0,
    endpoints: tuple[str, ...] = DEFAULT_ENDPOINTS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LoadSummary:
    """Run a concurrent virtual-user HTTP load smoke test against SkillDrift."""
    root = base_url.rstrip("/")
    latencies: list[float] = []
    success = 0
    client_errors = 0
    server_errors = 0
    started = time.perf_counter()
    deadline = started + max(duration_seconds, 0.5)

    client_kwargs: dict = {"base_url": root, "timeout": 10.0}
    if transport is not None:
        client_kwargs["transport"] = transport

    async with httpx.AsyncClient(**client_kwargs) as client:

        async def worker(worker_id: int) -> None:
            nonlocal success, client_errors, server_errors
            step = worker_id
            while time.perf_counter() < deadline:
                path = endpoints[step % len(endpoints)]
                step += 1
                t0 = time.perf_counter()
                try:
                    resp = await client.get(path)
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    latencies.append(elapsed_ms)
                    if resp.status_code < 400:
                        success += 1
                    elif resp.status_code < 500:
                        client_errors += 1
                    else:
                        server_errors += 1
                except Exception:
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    latencies.append(elapsed_ms)
                    server_errors += 1
                if think_ms > 0:
                    await asyncio.sleep(think_ms / 1000.0)

        await asyncio.gather(*(worker(idx) for idx in range(concurrency)))

    total_time = max(time.perf_counter() - started, 0.001)
    latencies.sort()
    total_reqs = len(latencies)
    return LoadSummary(
        total_requests=total_reqs,
        success_count=success,
        client_error_count=client_errors,
        server_error_count=server_errors,
        duration_seconds=round(total_time, 2),
        rps=round(total_reqs / total_time, 2),
        p50_ms=_percentile(latencies, 50),
        p95_ms=_percentile(latencies, 95),
        p99_ms=_percentile(latencies, 99),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run SkillDrift M8-2 load smoke test.")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--duration", type=float, default=15.0)
    parser.add_argument("--think-ms", type=float, default=200.0)
    parser.add_argument("--max-p95-ms", type=float, default=500.0)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    summary = asyncio.run(
        run_load_smoke(
            args.base_url,
            concurrency=args.concurrency,
            duration_seconds=args.duration,
            think_ms=args.think_ms,
        )
    )
    print(
        f"[Load] requests={summary.total_requests} rps={summary.rps} "
        f"ok={summary.success_count} 4xx={summary.client_error_count} "
        f"5xx={summary.server_error_count} p50={summary.p50_ms}ms "
        f"p95={summary.p95_ms}ms p99={summary.p99_ms}ms"
    )
    failed = False
    if summary.server_error_count > 0:
        print(
            f"[FAIL] Observed {summary.server_error_count} server/network errors",
            file=sys.stderr,
        )
        failed = True
    if summary.p95_ms > args.max_p95_ms:
        print(
            f"[FAIL] p95 latency {summary.p95_ms}ms exceeded {args.max_p95_ms}ms budget",
            file=sys.stderr,
        )
        failed = True
    if failed:
        sys.exit(1)
    print("[OK] Load smoke test passed all thresholds.")


if __name__ == "__main__":
    main()
