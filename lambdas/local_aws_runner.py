"""Local AWS fallback runner executing Api -> Solve (Docker) -> SelectBest locally."""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from lambdas.api.handler import lambda_handler as api_handler
from lambdas.select_best.handler import lambda_handler as select_best_handler
from solver.events import AddFamilyEvent
from solver.model import Family, Member


class _LocalS3:
    def __init__(self, root: Path) -> None:
        self.root = root

    def put_object(self, Bucket: str, Key: str, Body: bytes, **kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        p = self.root / Bucket / Key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(Body)
        return {"ETag": "local"}

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        p = self.root / Bucket / Key
        return {"Body": io.BytesIO(p.read_bytes())}


class _LocalTable:
    def __init__(self, keys: tuple[str, ...]) -> None:
        self.keys = keys
        self.rows: dict[tuple[Any, ...], dict[str, Any]] = {}

    def put_item(self, Item: dict[str, Any]) -> dict[str, Any]:
        self.rows[tuple(Item[k] for k in self.keys)] = dict(Item)
        return {}

    def get_item(self, Key: dict[str, Any]) -> dict[str, Any]:
        row = self.rows.get(tuple(Key[k] for k in self.keys))
        return {"Item": dict(row)} if row is not None else {}

    def update_item(
        self,
        Key: dict[str, Any],
        UpdateExpression: str,
        ExpressionAttributeNames: dict[str, str],
        ExpressionAttributeValues: dict[str, Any],
    ) -> dict[str, Any]:
        _ = (UpdateExpression, ExpressionAttributeNames)
        row = self.rows.setdefault(tuple(Key[k] for k in self.keys), dict(Key))
        row["status"] = ExpressionAttributeValues[":st"]
        row["updatedAt"] = ExpressionAttributeValues[":u"]
        row["planS3Key"] = ExpressionAttributeValues[":pk"]
        row["winningStrategy"] = ExpressionAttributeValues[":ws"]
        row["candidates"] = ExpressionAttributeValues[":cands"]
        row["explanation"] = ExpressionAttributeValues.get(":exp")
        return {}


class _LocalDDB:
    def __init__(self) -> None:
        self.tables = {
            "jobs": _LocalTable(("jobId",)),
            "versions": _LocalTable(("planId", "version")),
        }

    def Table(self, name: str) -> _LocalTable:
        return self.tables[name]


class _LocalSFN:
    def __init__(self) -> None:
        self.last_input: dict[str, Any] = {}

    def start_execution(self, stateMachineArn: str, name: str, input: str) -> dict[str, Any]:
        self.last_input = json.loads(input)
        return {"executionArn": f"arn:aws:states:local:0:execution:{name}"}


def _run_solve_in_docker(bucket_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Invoke sthira-solve:local container against local filesystem-backed S3 directory."""
    script = (
        "import io, json, pathlib, handler; "
        "root=pathlib.Path('/local_s3'); "
        "s3=type('S3',(),{"
        "'put_object': lambda self,Bucket,Key,Body,**kw: ("
        "(root/Bucket/Key).parent.mkdir(parents=True,exist_ok=True),"
        "(root/Bucket/Key).write_bytes(Body))[1],"
        "'get_object': lambda self,Bucket,Key: {'Body': io.BytesIO((root/Bucket/Key).read_bytes())}"
        "})(); "
        f"ev=json.loads({json.dumps(json.dumps(payload))}); "
        "print(json.dumps(handler.lambda_handler(ev, s3_client=s3)))"
    )
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-e",
            "SOLVER_WORKERS=2",
            "-v",
            f"{bucket_dir}:/local_s3",
            "--entrypoint",
            "python",
            "sthira-solve:local",
            "-c",
            script,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    last_line = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()][-1]
    return dict(json.loads(last_line))


def main() -> None:
    os.environ["ARTIFACTS_BUCKET"] = "local-bucket"
    os.environ["JOBS_TABLE"] = "jobs"
    os.environ["PLAN_VERSIONS_TABLE"] = "versions"
    os.environ["STATE_MACHINE_ARN"] = "arn:aws:states:local:0:stateMachine:sthira"
    os.environ["MAP_MAX_CONCURRENCY"] = "3"

    with tempfile.TemporaryDirectory() as tmp:
        s3_root = Path(tmp)
        s3 = _LocalS3(s3_root)
        ddb = _LocalDDB()
        sfn = _LocalSFN()

        gen = json.loads(
            api_handler(
                {
                    "requestContext": {"http": {"method": "POST"}},
                    "rawPath": "/instances/generate",
                    "body": json.dumps({"n_guests": 400, "seed": 42}),
                },
                s3_client=s3,
                ddb_resource=ddb,
                sfn_client=sfn,
            )["body"]
        )
        api_handler(
            {
                "requestContext": {"http": {"method": "POST"}},
                "rawPath": "/jobs",
                "body": json.dumps({"instance_key": gen["instance_key"], "time_limit_s": 10.0}),
            },
            s3_client=s3,
            ddb_resource=ddb,
            sfn_client=sfn,
        )
        cands1 = [_run_solve_in_docker(s3_root, item) for item in sfn.last_input["portfolio"]]
        sel1 = select_best_handler(
            {**sfn.last_input, "candidates": cands1}, ddb_resource=ddb, s3_client=s3
        )
        print("Static local-aws result:", sel1)

        ev = AddFamilyEvent(
            family=Family(id="F_LOCAL_NEW", side="bride", members=(Member("GL1"), Member("GL2")))
        ).to_dict()
        api_handler(
            {
                "requestContext": {"http": {"method": "POST"}},
                "rawPath": "/jobs",
                "body": json.dumps(
                    {
                        "instance_key": gen["instance_key"],
                        "plan_id": sfn.last_input["plan_id"],
                        "version": 2,
                        "prev_plan_key": sel1["plan_key"],
                        "change_event": ev,
                        "time_limit_s": 10.0,
                    }
                ),
            },
            s3_client=s3,
            ddb_resource=ddb,
            sfn_client=sfn,
        )
        cands2 = [_run_solve_in_docker(s3_root, item) for item in sfn.last_input["portfolio"]]
        sel2 = select_best_handler(
            {**sfn.last_input, "candidates": cands2}, ddb_resource=ddb, s3_client=s3
        )
        print("Repair local-aws result:", sel2)


if __name__ == "__main__":
    main()
