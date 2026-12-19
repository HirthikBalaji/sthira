"""AWS Lambda HTTP API handler for Sthira (async jobs, instances, plan versions)."""

from __future__ import annotations

import hmac
import json
import os
import re
import time
import uuid
from decimal import Decimal
from typing import Any

from solver.events import apply_event, event_from_dict
from solver.generator import generate_instance
from solver.model import Instance

_S3: Any | None = None
_DDB: Any | None = None
_SFN: Any | None = None


def _get_s3() -> Any:
    global _S3
    if _S3 is None:
        import boto3

        _S3 = boto3.client("s3")
    return _S3


def _get_ddb() -> Any:
    global _DDB
    if _DDB is None:
        import boto3

        _DDB = boto3.resource("dynamodb")
    return _DDB


def _get_sfn() -> Any:
    global _SFN
    if _SFN is None:
        import boto3

        _SFN = boto3.client("stepfunctions")
    return _SFN


class _DecimalEncoder(json.JSONEncoder):
    def default(self, o: Any) -> Any:
        if isinstance(o, Decimal):
            return int(o) if o == int(o) else float(o)
        return super().default(o)


_PLAN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _valid_s3_key(key: str, prefix: str) -> bool:
    return key.startswith(prefix) and key.endswith(".json") and ".." not in key


def _is_not_found(exc: Exception) -> bool:
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict):
        code = resp.get("Error", {}).get("Code", "")
        return code in ("NoSuchKey", "404", "NotFound")
    return "NoSuchKey" in str(exc)


def _resp(status: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
        },
        "body": json.dumps(body, cls=_DecimalEncoder),
    }


def lambda_handler(
    event: dict[str, Any],
    context: Any = None,
    s3_client: Any = None,
    ddb_resource: Any = None,
    sfn_client: Any = None,
) -> dict[str, Any]:
    """Handle HTTP API v2 routes for /instances/generate, /jobs, and /plans."""
    s3 = s3_client if s3_client is not None else _get_s3()
    ddb = ddb_resource if ddb_resource is not None else _get_ddb()
    sfn = sfn_client if sfn_client is not None else _get_sfn()

    bucket = os.environ["ARTIFACTS_BUCKET"]
    jobs_table = ddb.Table(os.environ["JOBS_TABLE"])
    versions_table = ddb.Table(os.environ["PLAN_VERSIONS_TABLE"])
    state_machine_arn = os.environ["STATE_MACHINE_ARN"]

    req_ctx = event.get("requestContext", {})
    http_info = req_ctx.get("http", {})
    method = str(http_info.get("method") or event.get("httpMethod") or "GET").upper()
    raw_path = str(event.get("rawPath") or event.get("path") or "/")
    path_params = event.get("pathParameters") or {}

    if method == "OPTIONS":
        return _resp(200, {"ok": True})

    expected_secret = os.environ.get("API_SECRET", "")
    if expected_secret:
        headers_lower = {str(k).lower(): str(v) for k, v in (event.get("headers") or {}).items()}
        provided = headers_lower.get("x-api-key", "")
        if not hmac.compare_digest(provided, expected_secret):
            return _resp(401, {"error": "Unauthorized"})

    body: dict[str, Any] = {}
    if event.get("body"):
        try:
            parsed = json.loads(event["body"])
        except json.JSONDecodeError:
            return _resp(400, {"error": "Invalid JSON body"})
        if not isinstance(parsed, dict):
            return _resp(400, {"error": "JSON body must be an object"})
        body = parsed

    if method == "POST" and raw_path == "/instances/generate":
        n_guests = int(body.get("n_guests", 400))
        if not (10 <= n_guests <= 800):
            return _resp(400, {"error": "n_guests must be between 10 and 800"})
        seed = int(body.get("seed", 42))
        fill_ratio = float(body.get("fill_ratio", 0.82))
        if not (0.3 <= fill_ratio <= 0.98):
            return _resp(400, {"error": "fill_ratio must be between 0.3 and 0.98"})
        inst = generate_instance(n_guests=n_guests, seed=seed, fill_ratio=fill_ratio)
        instance_id = f"inst-{uuid.uuid4().hex[:12]}"
        instance_key = f"instances/{instance_id}.json"
        s3.put_object(
            Bucket=bucket,
            Key=instance_key,
            Body=json.dumps(inst.to_dict()).encode("utf-8"),
            ContentType="application/json",
        )
        return _resp(
            201,
            {
                "instance_id": instance_id,
                "instance_key": instance_key,
                "n_guests": n_guests,
                "seed": seed,
                "n_families": len(inst.families),
                "n_tables": len(inst.tables),
            },
        )

    if method == "POST" and raw_path == "/jobs":
        job_id = f"job-{uuid.uuid4().hex[:12]}"
        plan_id = str(body.get("plan_id") or f"plan-{uuid.uuid4().hex[:10]}")
        if not _PLAN_ID_RE.match(plan_id):
            return _resp(400, {"error": "Invalid plan_id format"})
        version = int(body.get("version", 1))
        if not (1 <= version <= 10000):
            return _resp(400, {"error": "version must be between 1 and 10000"})
        time_limit_s = min(60.0, max(1.0, float(body.get("time_limit_s", 10.0))))

        # Resolve instance: either instance_key, inline instance dict, or seeded generate
        if body.get("instance_key"):
            instance_key = str(body["instance_key"])
            if not _valid_s3_key(instance_key, "instances/"):
                return _resp(400, {"error": "Invalid instance_key prefix"})
        elif body.get("instance"):
            inst = Instance.from_dict(body["instance"])
            instance_key = f"instances/{job_id}.json"
            s3.put_object(
                Bucket=bucket,
                Key=instance_key,
                Body=json.dumps(inst.to_dict()).encode("utf-8"),
                ContentType="application/json",
            )
        else:
            n_guests = int(body.get("n_guests", 400))
            if not (10 <= n_guests <= 800):
                return _resp(400, {"error": "n_guests must be between 10 and 800"})
            seed = int(body.get("seed", 42))
            fill_ratio = float(body.get("fill_ratio", 0.82))
            if not (0.3 <= fill_ratio <= 0.98):
                return _resp(400, {"error": "fill_ratio must be between 0.3 and 0.98"})
            inst = generate_instance(n_guests=n_guests, seed=seed, fill_ratio=fill_ratio)
            instance_key = f"instances/{job_id}.json"
            s3.put_object(
                Bucket=bucket,
                Key=instance_key,
                Body=json.dumps(inst.to_dict()).encode("utf-8"),
                ContentType="application/json",
            )

        prev_plan_key = body.get("prev_plan_key")
        if prev_plan_key is not None:
            prev_plan_key = str(prev_plan_key)
            if not _valid_s3_key(prev_plan_key, "plans/"):
                return _resp(400, {"error": "Invalid prev_plan_key prefix"})
        if not prev_plan_key and body.get("prev_plan"):
            prev_plan_key = f"plans/{plan_id}/v{max(0, version - 1)}_prev.json"
            s3.put_object(
                Bucket=bucket,
                Key=prev_plan_key,
                Body=json.dumps(body["prev_plan"]).encode("utf-8"),
                ContentType="application/json",
            )
        change_event = body.get("change_event")
        if change_event is not None:
            # Validate event schema early and persist updated instance for next version
            ev = event_from_dict(change_event)
            try:
                obj = s3.get_object(Bucket=bucket, Key=instance_key)
            except Exception as exc:
                if _is_not_found(exc):
                    return _resp(404, {"error": "Instance not found", "instance_key": instance_key})
                raise
            base_inst = Instance.from_dict(json.loads(obj["Body"].read().decode("utf-8")))
            _ = apply_event(base_inst, ev)  # validates references

        strategies = body.get("strategies")
        if not strategies:
            if prev_plan_key and change_event:
                if body.get("compare"):
                    strategies = [
                        {"strategy": "repair_lns", "seed": 42},
                        {"strategy": "repair_full_hint", "seed": 42},
                        {"strategy": "full_resolve_hint", "seed": 42},
                    ]
                else:
                    strategies = [
                        {"strategy": "repair_lns", "seed": 42},
                        {"strategy": "repair_full_hint", "seed": 42},
                    ]
            else:
                strategies = [
                    {"strategy": "static", "seed": 42},
                    {"strategy": "static", "seed": 101},
                ]

        portfolio = [
            {
                "bucket": bucket,
                "job_id": job_id,
                "instance_key": instance_key,
                "prev_plan_key": prev_plan_key,
                "change_event": change_event,
                "strategy": s["strategy"],
                "seed": int(s.get("seed", 42)),
                "time_limit_s": time_limit_s,
            }
            for s in strategies
        ]

        now_ts = int(time.time())
        ttl_ts = now_ts + 7 * 86400
        try:
            jobs_table.put_item(
                Item={
                    "jobId": job_id,
                    "planId": plan_id,
                    "version": version,
                    "status": "QUEUED",
                    "instanceS3Key": instance_key,
                    "prevPlanS3Key": prev_plan_key or "",
                    "createdAt": now_ts,
                    "updatedAt": now_ts,
                    "ttl": ttl_ts,
                },
                ConditionExpression="attribute_not_exists(jobId)",
            )
        except Exception as exc:
            resp = getattr(exc, "response", None)
            err_code = resp.get("Error", {}).get("Code") if isinstance(resp, dict) else ""
            if err_code == "ConditionalCheckFailedException":
                return _resp(409, {"error": "Job already exists", "job_id": job_id})
            raise

        sfn_input = {
            "bucket": bucket,
            "job_id": job_id,
            "plan_id": plan_id,
            "version": version,
            "instance_key": instance_key,
            "max_concurrency": int(os.environ.get("MAP_MAX_CONCURRENCY", "3")),
            "portfolio": portfolio,
        }
        exec_res = sfn.start_execution(
            stateMachineArn=state_machine_arn,
            name=job_id,
            input=json.dumps(sfn_input),
        )
        print(json.dumps({"event": "job_queued", "job_id": job_id, "plan_id": plan_id}))
        return _resp(
            202,
            {
                "job_id": job_id,
                "plan_id": plan_id,
                "version": version,
                "status": "QUEUED",
                "instance_key": instance_key,
                "execution_arn": exec_res.get("executionArn"),
            },
        )

    if method == "GET" and raw_path.startswith("/jobs/"):
        job_id = str(path_params.get("id") or raw_path.split("/jobs/")[-1])
        res = jobs_table.get_item(Key={"jobId": job_id})
        item = res.get("Item")
        if not item:
            return _resp(404, {"error": "Job not found", "job_id": job_id})
        return _resp(200, item)

    if method == "GET" and "/plans/" in raw_path and "/versions" in raw_path:
        plan_id = str(path_params.get("planId") or raw_path.split("/plans/")[1].split("/")[0])
        v_param = path_params.get("v")
        if v_param is not None or not raw_path.endswith("/versions"):
            ver = int(v_param if v_param is not None else raw_path.split("/versions/")[-1])
            res = versions_table.get_item(Key={"planId": plan_id, "version": ver})
            item = res.get("Item")
            if not item:
                return _resp(404, {"error": "Plan version not found"})
            if item.get("planS3Key"):
                try:
                    obj = s3.get_object(Bucket=bucket, Key=str(item["planS3Key"]))
                except Exception as exc:
                    if _is_not_found(exc):
                        return _resp(404, {"error": "Plan artifact not found or expired"})
                    raise
                item["plan"] = json.loads(obj["Body"].read().decode("utf-8"))
            return _resp(200, item)
        from boto3.dynamodb.conditions import Key

        q_res = versions_table.query(KeyConditionExpression=Key("planId").eq(plan_id))
        return _resp(200, {"plan_id": plan_id, "versions": q_res.get("Items", [])})

    _ = context
    return _resp(404, {"error": "Route not found", "method": method, "path": raw_path})
