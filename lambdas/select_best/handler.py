"""AWS Lambda handler for selecting the best portfolio candidate and writing DynamoDB."""

from __future__ import annotations

import json
import os
import time
from decimal import Decimal
from typing import Any

_DDB: Any | None = None
_S3: Any | None = None


def _get_ddb() -> Any:
    global _DDB
    if _DDB is None:
        import boto3

        _DDB = boto3.resource("dynamodb")
    return _DDB


def _get_s3() -> Any:
    global _S3
    if _S3 is None:
        import boto3

        _S3 = boto3.client("s3")
    return _S3


def _to_ddb(obj: Any) -> Any:
    """Recursively convert floats to Decimal for DynamoDB."""
    if isinstance(obj, float):
        return Decimal(str(round(obj, 6)))
    if isinstance(obj, dict):
        return {k: _to_ddb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_ddb(v) for v in obj]
    return obj


def pick_best_candidate(candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Select best valid candidate by (violations==0, fewest weighted_moves, highest soft_score)."""
    valid = [
        c
        for c in candidates
        if c.get("plan_key")
        and int(c.get("violations", 1)) == 0
        and c.get("status") in ("OPTIMAL", "FEASIBLE")
    ]
    if not valid:
        return None
    def _key(c: dict[str, Any]) -> tuple[int, float]:
        wm = c.get("weighted_moves")
        ss = c.get("soft_score")
        return (
            int(wm) if wm is not None else 10**9,
            -float(ss) if ss is not None else 1e9,
        )

    return min(valid, key=_key)


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    ddb_resource: Any = None,
    s3_client: Any = None,
) -> dict[str, Any]:
    """Select winning plan, copy to canonical plan S3 key, and update DynamoDB."""
    ddb = ddb_resource if ddb_resource is not None else _get_ddb()
    s3 = s3_client if s3_client is not None else _get_s3()

    bucket = str(event.get("bucket") or os.environ["ARTIFACTS_BUCKET"])
    jobs_table_name = os.environ["JOBS_TABLE"]
    versions_table_name = os.environ["PLAN_VERSIONS_TABLE"]

    job_id = str(event["job_id"])
    plan_id = str(event["plan_id"])
    version = int(event["version"])
    candidates: list[dict[str, Any]] = list(event.get("candidates", []))

    best = pick_best_candidate(candidates)
    now_ts = int(time.time())

    if best is not None:
        final_status = "COMPLETED"
        final_plan_key = f"plans/{plan_id}/v{version}.json"
        # Copy winning plan JSON to canonical version key
        obj = s3.get_object(Bucket=bucket, Key=str(best["plan_key"]))
        plan_bytes = obj["Body"].read()
        s3.put_object(
            Bucket=bucket,
            Key=final_plan_key,
            Body=plan_bytes,
            ContentType="application/json",
        )
        ddb.Table(versions_table_name).put_item(
            Item=_to_ddb(
                {
                    "planId": plan_id,
                    "version": version,
                    "jobId": job_id,
                    "planS3Key": final_plan_key,
                    "instanceS3Key": event.get("instance_key", ""),
                    "winningStrategy": best.get("strategy"),
                    "weightedMoves": best.get("weighted_moves"),
                    "guestsMoved": best.get("guests_moved"),
                    "softScore": best.get("soft_score"),
                    "solveTimeS": best.get("solve_time_s"),
                    "candidates": candidates,
                    "createdAt": now_ts,
                    "ttl": now_ts + 7 * 86400,
                }
            )
        )
    else:
        any_infeasible = any(c.get("status") == "INFEASIBLE" for c in candidates)
        final_status = "INFEASIBLE" if any_infeasible else "FAILED"
        final_plan_key = ""

    explanation = next((c.get("explanation") for c in candidates if c.get("explanation")), None)

    ddb.Table(jobs_table_name).update_item(
        Key={"jobId": job_id},
        UpdateExpression=(
            "SET #st = :st, updatedAt = :u, planS3Key = :pk, "
            "winningStrategy = :ws, candidates = :cands, explanation = :exp, #ttl = :ttl"
        ),
        ExpressionAttributeNames={"#st": "status", "#ttl": "ttl"},
        ExpressionAttributeValues=_to_ddb(
            {
                ":st": final_status,
                ":u": now_ts,
                ":pk": final_plan_key,
                ":ws": best.get("strategy") if best else None,
                ":cands": candidates,
                ":exp": explanation,
                ":ttl": now_ts + 7 * 86400,
            }
        ),
    )

    result = {
        "job_id": job_id,
        "plan_id": plan_id,
        "version": version,
        "status": final_status,
        "plan_key": final_plan_key or None,
        "winning_strategy": best.get("strategy") if best else None,
        "guests_moved": best.get("guests_moved") if best else None,
        "solve_time_s": best.get("solve_time_s") if best else None,
        "explanation": explanation,
    }
    print(json.dumps({"event": "select_best", **result}))
    _ = context
    return result
