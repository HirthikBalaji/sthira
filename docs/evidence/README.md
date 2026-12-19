# Sthira Phase 4 AWS Deployment Evidence (`ap-south-1`)

- **Account ID:** `653848402055`
- **Region:** `ap-south-1`
- **Stack Name:** `sthira-stack`
- **ApiUrl:** `https://tfvsisj0fe.execute-api.ap-south-1.amazonaws.com`
- **BucketName:** `sthira-stack-artifactsbucket-wbv4pjuvzwke`
- **SolveFunctionName:** `sthira-stack-SolveFunction-73KUXBBTfyeF`
- **StateMachineArn:** `arn:aws:states:ap-south-1:653848402055:stateMachine:SthiraStateMachine-zSUsEOghNMXh`

## Files
- `stack_outputs.json`: CloudFormation `Outputs` from `sthira-stack`.
- `sfn_execution.json`: Complete Step Functions `describe-execution` input and output JSON.
- `cw_cold_starts.json`: CloudWatch `REPORT` lines showing `Init Duration` (`2780.02 ms`, `2884.10 ms`, `2360.66 ms`) and `Max Memory Used` (`254–348 MB / 3008 MB`).
- `cw_candidates.json`: All structured `solve_candidate` JSON logs across 1 static + 21 repair portfolio executions.

## Measured Live AWS Latencies (400-guest instance, `3008 MB`, `SOLVER_WORKERS=2`)
- **Cold-start `Init Duration` (3 containers):** `2.36 s`, `2.78 s`, `2.88 s`
- **End-to-end API + Step Functions portfolio wall time (21 repairs):** `p50 = 11.65 s`, `p95 = 12.66 s` (`22/22` `COMPLETED`, `21/21` won by `repair_lns`)
- **Inside Lambda solve time (21 repairs):**
  - `repair_lns`: `p50 = 0.0326 s`, `p95 = 0.0362 s`
  - `repair_full_hint`: `p50 = 0.8877 s`, `p95 = 0.9790 s`
  - `full_resolve_hint`: `p50 = 10.3138 s`, `p95 = 10.3238 s`

## Exact AWS Console Pages to Screenshot (`ap-south-1`)
1. **Step Functions -> State machines -> `SthiraStateMachine-zSUsEOghNMXh` -> Executions -> Graph view** (showing parallel `RunPortfolio` Map branches + `SelectBest`).
2. **DynamoDB -> Tables -> `PlanVersionsTable` -> Explore table items** (showing versioned plan pointers, `winningStrategy`, `guestsMoved`, `planS3Key`).
3. **S3 -> `sthira-stack-artifactsbucket-wbv4pjuvzwke` -> `instances/` & `plans/`** (showing S3 pointer pattern).
4. **CloudWatch -> Log groups -> `/aws/lambda/sthira-stack-SolveFunction-73KUXBBTfyeF`** (structured `solve_candidate` JSON logs + `REPORT Init Duration`).
5. **CloudWatch -> Metrics / Lambda -> `sthira-stack-SolveFunction-73KUXBBTfyeF` -> Monitor** (Duration, Invocations, Errors=0).
