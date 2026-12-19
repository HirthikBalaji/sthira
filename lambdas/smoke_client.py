"""CLI smoke-test client for deployed Sthira HTTP API."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import time
import urllib.request
from typing import Any

from solver.events import AddFamilyEvent
from solver.model import Family, Member


def _http_json(
    method: str,
    url: str,
    body: dict[str, Any] | None = None,
    api_key: str = "",
) -> dict[str, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["x-api-key"] = api_key
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers=headers,
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return dict(json.loads(resp.read().decode("utf-8")))


def _poll_job(
    base_url: str, job_id: str, api_key: str = "", timeout_s: float = 120.0
) -> dict[str, Any]:
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout_s:
        res = _http_json("GET", f"{base_url}/jobs/{job_id}", api_key=api_key)
        if res.get("status") in ("COMPLETED", "INFEASIBLE", "FAILED"):
            return res
        time.sleep(1.0)
    raise TimeoutError(f"Job {job_id} did not finish within {timeout_s}s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sthira deployed API smoke client")
    parser.add_argument("--api-url", required=True, help="HTTP API base URL")
    parser.add_argument("--api-key", default=os.environ.get("STHIRA_API_KEY", ""))
    parser.add_argument("--n-guests", type=int, default=400)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--repair-runs", type=int, default=1)
    args = parser.parse_args(argv)
    base = args.api_url.rstrip("/")

    # 1. Generate seeded 400-guest instance
    gen = _http_json(
        "POST",
        f"{base}/instances/generate",
        {"n_guests": args.n_guests, "seed": args.seed},
        api_key=args.api_key,
    )
    print(f"Generated: {gen}")

    # 2. Static solve
    t0 = time.perf_counter()
    job1 = _http_json(
        "POST",
        f"{base}/jobs",
        {"instance_key": gen["instance_key"], "version": 1},
        api_key=args.api_key,
    )
    done1 = _poll_job(base, job1["job_id"], api_key=args.api_key)
    print(
        f"Static job {job1['job_id']}: status={done1['status']}, "
        f"wall={time.perf_counter() - t0:.2f}s, plan={done1.get('planS3Key')}"
    )
    if done1["status"] != "COMPLETED":
        return 1

    # 3. Repair runs (warm/cold latency measurement)
    latencies: list[float] = []
    for idx in range(args.repair_runs):
        ev = AddFamilyEvent(
            family=Family(
                id=f"F_SMOKE_{idx}",
                side="bride",
                members=(Member(id=f"GS{idx}_1"), Member(id=f"GS{idx}_2")),
            )
        ).to_dict()
        tr0 = time.perf_counter()
        j_rep = _http_json(
            "POST",
            f"{base}/jobs",
            {
                "instance_key": gen["instance_key"],
                "plan_id": job1["plan_id"],
                "version": idx + 2,
                "prev_plan_key": done1["planS3Key"],
                "change_event": ev,
            },
            api_key=args.api_key,
        )
        done_r = _poll_job(base, j_rep["job_id"], api_key=args.api_key)
        dt = time.perf_counter() - tr0
        latencies.append(dt)
        print(
            f"Repair {idx + 1}/{args.repair_runs}: status={done_r['status']}, "
            f"winner={done_r.get('winningStrategy')}, wall={dt:.2f}s"
        )

    if len(latencies) >= 2:
        lat_sorted = sorted(latencies)
        p95 = lat_sorted[min(len(lat_sorted) - 1, int(0.95 * len(lat_sorted)))]
        print(f"Repair wall p50={statistics.median(latencies):.2f}s, p95={p95:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
