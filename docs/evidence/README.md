# Sthira Phase 4 AWS Deployment Evidence (`ap-south-1`)

- **Account ID:** `<REDACTED_ACCOUNT_ID>`
- **Region:** `ap-south-1`
- **Stack Name:** `sthira-stack`
- **ApiUrl:** `<REDACTED_API_URL>`
- **BucketName:** `sthira-stack-artifactsbucket-wbv4pjuvzwke`
- **SolveFunctionName:** `sthira-stack-SolveFunction-73KUXBBTfyeF`
- **StateMachineArn:** `arn:aws:states:ap-south-1:<REDACTED_ACCOUNT_ID>:stateMachine:SthiraStateMachine-zSUsEOghNMXh`

## Files
- `stack_outputs.json`: CloudFormation `Outputs` from `sthira-stack`.
- `sfn_execution.json`: Complete Step Functions `describe-execution` input and output JSON.
- `cw_cold_starts.json`: CloudWatch `REPORT` lines showing `Init Duration` (`2780.02 ms`, `2884.10 ms`, `2360.66 ms`) and `Max Memory Used` (`254–348 MB / 3008 MB`).
- `cw_candidates.json`: All structured `solve_candidate` JSON logs across 1 static + 21 repair portfolio executions.

## Measured Live AWS Latencies (400-guest instance, `3008 MB`, `SOLVER_WORKERS=2`)
- **Cold-start `Init Duration` (zip `SolveFunction`):** `2.32–2.88 s` (`Max Memory Used`: `254–354 MB / 3008 MB`)
- **2-branch repair portfolio (`repair_lns` + `repair_full_hint`):**
  - Latest 30-call API-level warm run (after 3 warm-ups, `0/30` cold starts): `p50 = 1.96 s`, `p95 = 2.66 s` (`30/30 COMPLETED`, `repair_full_hint` won `30/30` soft-score tie-breaks; inside Lambda: `repair_lns` `p50 = 0.0313 s` / `p95 = 0.0332 s`, `repair_full_hint` `p50 = 0.8689 s` / `p95 = 0.9855 s`).
  - Earlier 21-call run: `p50 = 1.88 s`, `p95 = 2.92 s` (`21/21 COMPLETED`, `repair_lns` won `21/21`). The winning strategy varies by run (both reach the same median moves; the winner is decided by soft score). End-to-end latency is bounded by the slower fallback branch (`repair_full_hint` `~0.87 s` solver time), giving `~2 s` end-to-end vs `~0.03 s` for `repair_lns` alone; a `repair_lns`-only fast path is future work.
- **Live infeasible path (`job-98d534a9e340` on `demo/scenario.json`):** `INFEASIBLE` in `17.345 s` wall time (including cold start + `3.4706 s` core shrink), returning a proven-minimal 3-constraint core (`H5_MUST_SEPARATE(F38, F70)`, `H7_FIXED(F38, T23)`, `H7_FIXED(F70, T31)`) and relaxation actions.

## Exact AWS Console Pages to Screenshot (`ap-south-1`)
1. **Step Functions -> State machines -> `SthiraStateMachine-zSUsEOghNMXh` -> Executions -> Graph view** (showing parallel `RunPortfolio` Map branches + `SelectBest`).
2. **DynamoDB -> Tables -> `PlanVersionsTable` -> Explore table items** (showing versioned plan pointers, `winningStrategy`, `guestsMoved`, `planS3Key`).
3. **S3 -> `sthira-stack-artifactsbucket-wbv4pjuvzwke` -> `instances/` & `plans/`** (showing S3 pointer pattern).
4. **CloudWatch -> Log groups -> `/aws/lambda/sthira-stack-SolveFunction-73KUXBBTfyeF`** (structured `solve_candidate` JSON logs + `REPORT Init Duration`).
5. **CloudWatch -> Metrics / Lambda -> `sthira-stack-SolveFunction-73KUXBBTfyeF` -> Monitor** (Duration, Invocations, Errors=0).
