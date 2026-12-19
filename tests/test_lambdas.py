"""Unit tests for Phase 4 Lambda handlers (api, solve, select_best) using in-memory mocks."""

from __future__ import annotations

import importlib.util
import io
import json
import os
from pathlib import Path
from typing import Any

from solver.events import AddFamilyEvent
from solver.model import Family, Member


def _load_handler(rel_path: str, module_name: str) -> Any:
    spec = importlib.util.spec_from_file_location(module_name, Path(rel_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, **kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        self.objects[(Bucket, Key)] = Body
        return {"ETag": "mock"}

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        if (Bucket, Key) not in self.objects:
            raise KeyError(f"NoSuchKey: {Bucket}/{Key}")
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}


class FakeTable:
    def __init__(self, key_fields: tuple[str, ...]) -> None:
        self.key_fields = key_fields
        self.rows: dict[tuple[Any, ...], dict[str, Any]] = {}

    def put_item(
        self, Item: dict[str, Any], ConditionExpression: str | None = None
    ) -> dict[str, Any]:
        k = tuple(Item[f] for f in self.key_fields)
        if ConditionExpression and k in self.rows:
            raise RuntimeError("ConditionalCheckFailedException")
        self.rows[k] = dict(Item)
        return {}

    def get_item(self, Key: dict[str, Any]) -> dict[str, Any]:
        k = tuple(Key[f] for f in self.key_fields)
        item = self.rows.get(k)
        return {"Item": dict(item)} if item is not None else {}

    def update_item(
        self,
        Key: dict[str, Any],
        UpdateExpression: str,
        ExpressionAttributeNames: dict[str, str],
        ExpressionAttributeValues: dict[str, Any],
    ) -> dict[str, Any]:
        _ = (UpdateExpression, ExpressionAttributeNames)
        k = tuple(Key[f] for f in self.key_fields)
        row = self.rows.setdefault(k, dict(Key))
        row["status"] = ExpressionAttributeValues[":st"]
        row["updatedAt"] = ExpressionAttributeValues[":u"]
        row["planS3Key"] = ExpressionAttributeValues[":pk"]
        row["winningStrategy"] = ExpressionAttributeValues[":ws"]
        row["candidates"] = ExpressionAttributeValues[":cands"]
        row["explanation"] = ExpressionAttributeValues.get(":exp")
        return {}

    def query(self, **kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        return {"Items": list(self.rows.values())}


class FakeDDB:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "jobs": FakeTable(("jobId",)),
            "versions": FakeTable(("planId", "version")),
        }

    def Table(self, name: str) -> FakeTable:
        return self.tables[name]


class FakeSFN:
    def __init__(self) -> None:
        self.executions: list[dict[str, Any]] = []

    def start_execution(
        self, stateMachineArn: str, name: str, input: str
    ) -> dict[str, Any]:
        self.executions.append(
            {"arn": stateMachineArn, "name": name, "input": json.loads(input)}
        )
        return {"executionArn": f"arn:aws:states:local:000:execution:{name}"}


def test_api_solve_select_best_end_to_end_mocked() -> None:
    os.environ["ARTIFACTS_BUCKET"] = "test-bucket"
    os.environ["JOBS_TABLE"] = "jobs"
    os.environ["PLAN_VERSIONS_TABLE"] = "versions"
    os.environ["STATE_MACHINE_ARN"] = "arn:aws:states:local:000:stateMachine:sthira"
    os.environ["SOLVER_WORKERS"] = "2"

    api_mod = _load_handler("lambdas/api/handler.py", "lambda_api_test")
    solve_mod = _load_handler("lambdas/solve/handler.py", "lambda_solve_test")
    select_mod = _load_handler("lambdas/select_best/handler.py", "lambda_select_test")

    s3 = FakeS3()
    ddb = FakeDDB()
    sfn = FakeSFN()

    # 1. Generate 60-guest instance via API
    gen_resp = api_mod.lambda_handler(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": "/instances/generate",
            "body": json.dumps({"n_guests": 60, "seed": 7}),
        },
        s3_client=s3,
        ddb_resource=ddb,
        sfn_client=sfn,
    )
    assert gen_resp["statusCode"] == 201
    gen_body = json.loads(gen_resp["body"])

    # 2. Submit static solve job
    job1_resp = api_mod.lambda_handler(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": "/jobs",
            "body": json.dumps({"instance_key": gen_body["instance_key"], "time_limit_s": 5.0}),
        },
        s3_client=s3,
        ddb_resource=ddb,
        sfn_client=sfn,
    )
    assert job1_resp["statusCode"] == 202
    sfn_in1 = sfn.executions[-1]["input"]

    # 3. Execute solve Lambda for each portfolio branch
    cands1 = [solve_mod.lambda_handler(item, s3_client=s3) for item in sfn_in1["portfolio"]]
    assert all(c["violations"] == 0 for c in cands1)

    # 4. Execute select_best Lambda
    sel1 = select_mod.lambda_handler(
        {
            "bucket": sfn_in1["bucket"],
            "job_id": sfn_in1["job_id"],
            "plan_id": sfn_in1["plan_id"],
            "version": sfn_in1["version"],
            "instance_key": sfn_in1["instance_key"],
            "candidates": cands1,
        },
        ddb_resource=ddb,
        s3_client=s3,
    )
    assert sel1["status"] == "COMPLETED"
    assert sel1["plan_key"] is not None

    # 5. Submit repair job with late RSVP
    ev = AddFamilyEvent(
        family=Family(id="F_MOCK_NEW", side="bride", members=(Member("GM1"), Member("GM2")))
    ).to_dict()
    job2_resp = api_mod.lambda_handler(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": "/jobs",
            "body": json.dumps(
                {
                    "instance_key": gen_body["instance_key"],
                    "plan_id": sfn_in1["plan_id"],
                    "version": 2,
                    "prev_plan_key": sel1["plan_key"],
                    "change_event": ev,
                    "time_limit_s": 5.0,
                }
            ),
        },
        s3_client=s3,
        ddb_resource=ddb,
        sfn_client=sfn,
    )
    assert job2_resp["statusCode"] == 202
    sfn_in2 = sfn.executions[-1]["input"]
    cands2 = [solve_mod.lambda_handler(item, s3_client=s3) for item in sfn_in2["portfolio"]]
    sel2 = select_mod.lambda_handler(
        {
            "bucket": sfn_in2["bucket"],
            "job_id": sfn_in2["job_id"],
            "plan_id": sfn_in2["plan_id"],
            "version": 2,
            "instance_key": sfn_in2["instance_key"],
            "candidates": cands2,
        },
        ddb_resource=ddb,
        s3_client=s3,
    )
    assert sel2["status"] == "COMPLETED"

    # 6. Query GET /jobs/{id} and GET /plans/{planId}/versions/2
    get_j = api_mod.lambda_handler(
        {
            "requestContext": {"http": {"method": "GET"}},
            "rawPath": f"/jobs/{sfn_in2['job_id']}",
            "pathParameters": {"id": sfn_in2["job_id"]},
        },
        s3_client=s3,
        ddb_resource=ddb,
        sfn_client=sfn,
    )
    assert get_j["statusCode"] == 200
    assert json.loads(get_j["body"])["status"] == "COMPLETED"

    get_v = api_mod.lambda_handler(
        {
            "requestContext": {"http": {"method": "GET"}},
            "rawPath": f"/plans/{sfn_in1['plan_id']}/versions/2",
            "pathParameters": {"planId": sfn_in1["plan_id"], "v": "2"},
        },
        s3_client=s3,
        ddb_resource=ddb,
        sfn_client=sfn,
    )
    assert get_v["statusCode"] == 200
    assert "plan" in json.loads(get_v["body"])

    # 7. Shared-secret check returns 401 when API_SECRET is set and x-api-key is missing/wrong
    os.environ["API_SECRET"] = "test-secret-123456"
    try:
        missing_key = api_mod.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET"}},
                "rawPath": f"/jobs/{sfn_in2['job_id']}",
                "headers": {},
            },
            s3_client=s3,
            ddb_resource=ddb,
            sfn_client=sfn,
        )
        assert missing_key["statusCode"] == 401
        assert "Access-Control-Allow-Origin" not in missing_key["headers"]
        unauth = api_mod.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET"}},
                "rawPath": f"/jobs/{sfn_in2['job_id']}",
                "headers": {"x-api-key": "wrong"},
            },
            s3_client=s3,
            ddb_resource=ddb,
            sfn_client=sfn,
        )
        assert unauth["statusCode"] == 401
        auth = api_mod.lambda_handler(
            {
                "requestContext": {"http": {"method": "GET"}},
                "rawPath": f"/jobs/{sfn_in2['job_id']}",
                "pathParameters": {"id": sfn_in2['job_id']},
                "headers": {"X-Api-Key": "test-secret-123456"},
            },
            s3_client=s3,
            ddb_resource=ddb,
            sfn_client=sfn,
        )
        assert auth["statusCode"] == 200
    finally:
        os.environ.pop("API_SECRET", None)

    # 8. Input validation: malformed JSON -> 400, bad n_guests/prefix -> 400, NoSuchKey -> 404
    bad_json = api_mod.lambda_handler(
        {"requestContext": {"http": {"method": "POST"}}, "rawPath": "/jobs", "body": "{bad"},
        s3_client=s3,
        ddb_resource=ddb,
        sfn_client=sfn,
    )
    assert bad_json["statusCode"] == 400
    bad_guests = api_mod.lambda_handler(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": "/instances/generate",
            "body": json.dumps({"n_guests": 5000}),
        },
        s3_client=s3,
        ddb_resource=ddb,
        sfn_client=sfn,
    )
    assert bad_guests["statusCode"] == 400
    bad_prefix = api_mod.lambda_handler(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": "/jobs",
            "body": json.dumps({"instance_key": "plans/escape.json"}),
        },
        s3_client=s3,
        ddb_resource=ddb,
        sfn_client=sfn,
    )
    assert bad_prefix["statusCode"] == 400
    missing_s3 = api_mod.lambda_handler(
        {
            "requestContext": {"http": {"method": "POST"}},
            "rawPath": "/jobs",
            "body": json.dumps(
                {
                    "instance_key": "instances/does-not-exist.json",
                    "change_event": {"kind": "BLOCK_TABLE", "table_id": "T1"},
                }
            ),
        },
        s3_client=s3,
        ddb_resource=ddb,
        sfn_client=sfn,
    )
    assert missing_s3["statusCode"] == 404
