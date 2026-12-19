"""AWS Lambda container handler for Sthira CP-SAT static solve and repair."""

from __future__ import annotations

import json
import os
import time
from typing import Any

from solver.baselines import full_resolve_hint
from solver.cpsat import SolverConfig, solve_static
from solver.events import apply_event, event_from_dict
from solver.explain import explain_infeasibility
from solver.model import Instance, Plan
from solver.repair import RepairConfig, repair_full, repair_lns

_INIT_START = time.perf_counter()
_S3_CLIENT: Any | None = None
_COLD_START = True
_INIT_DURATION_S = round(time.perf_counter() - _INIT_START, 4)


def _get_s3() -> Any:
    global _S3_CLIENT
    if _S3_CLIENT is None:
        import boto3

        _S3_CLIENT = boto3.client("s3")
    return _S3_CLIENT


def _read_s3_json(bucket: str, key: str, s3_client: Any) -> dict[str, Any]:
    obj = s3_client.get_object(Bucket=bucket, Key=key)
    return dict(json.loads(obj["Body"].read().decode("utf-8")))


def _write_s3_json(bucket: str, key: str, payload: dict[str, Any], s3_client: Any) -> None:
    s3_client.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(payload).encode("utf-8"),
        ContentType="application/json",
    )


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    s3_client: Any = None,
) -> dict[str, Any]:
    """Execute one portfolio strategy (static or repair) and persist candidate plan to S3."""
    global _COLD_START
    t0 = time.perf_counter()
    is_cold = _COLD_START
    _COLD_START = False

    s3 = s3_client if s3_client is not None else _get_s3()
    bucket = str(event.get("bucket") or os.environ["ARTIFACTS_BUCKET"])
    job_id = str(event["job_id"])
    strategy = str(event.get("strategy", "repair_lns"))
    seed = int(event.get("seed", 42))
    workers = int(event.get("num_workers") or os.environ.get("SOLVER_WORKERS", "2"))
    raw_limit = float(event.get("time_limit_s") or os.environ.get("SOLVER_TIME_LIMIT_S", "15.0"))
    # Never allow solver to exceed the 120s Lambda timeout (leave 30s headroom for S3 I/O + explain)
    time_limit_s = min(max(0.5, raw_limit), 90.0)

    instance_key = str(event["instance_key"])
    inst = Instance.from_dict(_read_s3_json(bucket, instance_key, s3))

    prev_plan_key = event.get("prev_plan_key")
    change_event_dict = event.get("change_event")

    candidate_key = f"jobs/{job_id}/candidates/{strategy}_{seed}.json"
    out: dict[str, Any]

    if prev_plan_key and change_event_dict:
        prev_plan = Plan.from_dict(_read_s3_json(bucket, str(prev_plan_key), s3))
        ev = event_from_dict(change_event_dict)
        next_inst = apply_event(inst, ev)
        cfg = RepairConfig(time_limit_s=time_limit_s, num_workers=workers, random_seed=seed)

        if strategy == "repair_lns":
            r_res = repair_lns(next_inst, prev_plan, cfg)
        elif strategy == "repair_full_hint":
            r_res = repair_full(next_inst, prev_plan, cfg)
        elif strategy == "full_resolve_hint":
            r_res = full_resolve_hint(next_inst, prev_plan, cfg)
        else:
            raise ValueError(f"Unknown repair strategy: {strategy}")

        plan_key: str | None = None
        explanation_dict: dict[str, Any] | None = None
        if r_res.plan is not None:
            _write_s3_json(bucket, candidate_key, r_res.plan.to_dict(), s3)
            plan_key = candidate_key
        elif r_res.status == "INFEASIBLE":
            explanation_dict = explain_infeasibility(next_inst, shrink_budget_s=10.0).to_dict()

        out = {
            "job_id": job_id,
            "mode": "repair",
            "strategy": strategy,
            "seed": seed,
            "status": r_res.status,
            "plan_key": plan_key,
            "violations": len(r_res.violations),
            "weighted_moves": r_res.weighted_moves,
            "guests_moved": r_res.guests_moved,
            "families_moved": r_res.families_moved,
            "soft_score": r_res.soft_score,
            "solve_time_s": round(r_res.solve_time_s, 4),
            "explanation": explanation_dict,
            "cold_start": is_cold,
            "init_duration_s": _INIT_DURATION_S,
            "handler_time_s": round(time.perf_counter() - t0, 4),
        }
    else:
        s_res = solve_static(
            inst,
            SolverConfig(time_limit_s=time_limit_s, num_workers=workers, random_seed=seed),
        )
        plan_key = None
        explanation_dict = None
        if s_res.plan is not None:
            _write_s3_json(bucket, candidate_key, s_res.plan.to_dict(), s3)
            plan_key = candidate_key
        elif s_res.status == "INFEASIBLE":
            explanation_dict = explain_infeasibility(inst, shrink_budget_s=10.0).to_dict()

        out = {
            "job_id": job_id,
            "mode": "static",
            "strategy": strategy,
            "seed": seed,
            "status": s_res.status,
            "plan_key": plan_key,
            "violations": len(s_res.violations),
            "weighted_moves": 0,
            "guests_moved": 0,
            "families_moved": 0,
            "soft_score": s_res.objective_value,
            "solve_time_s": round(s_res.solve_time_s, 4),
            "explanation": explanation_dict,
            "cold_start": is_cold,
            "init_duration_s": _INIT_DURATION_S,
            "handler_time_s": round(time.perf_counter() - t0, 4),
        }

    # Structured JSON log for CloudWatch
    print(json.dumps({"event": "solve_candidate", **out}))
    _ = context
    return out
