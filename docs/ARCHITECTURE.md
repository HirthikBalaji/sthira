# Sthira Architecture

Sthira separates pure combinatorial optimization (`solver/`) from cloud orchestration (`infra/`, `lambdas/`), so the entire solver, geometry engine, independent validator, and benchmark suite run locally without an AWS account and deploy cleanly to AWS via SAM.

## System Architecture

```mermaid
flowchart LR
    UI["React + Vite + SVG UI (GitHub Pages / Amplify / Offline Mock)"] -->|"POST /jobs, GET /jobs/{id}"| APIGW["API Gateway (HTTP API)"]
    APIGW --> API["ApiFunction (Lambda zip)"]
    API -->|"Write instance/event JSON"| S3["S3 ArtifactsBucket (AES256, 7d expiry)"]
    API -->|"Put Job (QUEUED)"| DDB_J["DynamoDB JobsTable"]
    API -->|"StartExecution (S3 keys only)"| SFN["Step Functions (Standard)"]

    SFN --> MAP["Map (MaxConcurrency <= 3)"]
    MAP -->|"repair_lns (neighbourhood-widening)"| SOLVE["SolveFunction (Python 3.12 zip Lambda, 241 MB, 3008 MB, 2 vCPU)"]
    MAP -->|"repair_full_hint"| SOLVE
    MAP -->|"full_resolve_hint (compare=true / static)"| SOLVE
    SOLVE -->|"Read instance, write candidate plan"| S3
    SOLVE -->|"Structured JSON logs"| CW["CloudWatch Logs (7d retention)"]

    MAP --> SELECT["SelectBestFunction (Lambda zip)"]
    SELECT -->|"Copy winner to plans/{planId}/vN.json"| S3
    SELECT -->|"Write PlanVersion"| DDB_V["DynamoDB PlanVersionsTable"]
    SELECT -->|"Update Job (COMPLETED / INFEASIBLE + explanation)"| DDB_J
```

## Key Design Points

1. **S3 Pointer Pattern:** Step Functions payloads are capped at 256 KB and DynamoDB items at 400 KB. A 400-guest instance JSON (~100+ KB) and plan JSON are stored in `ArtifactsBucket` (encrypted, 7-day lifecycle expiry), while Step Functions and DynamoDB store only S3 keys, metrics, and explanations.
2. **Async Job Flow:** API Gateway HTTP API has a ~30 s integration limit, so `POST /jobs` returns `202 Accepted` immediately and the UI/CLI polls `GET /jobs/{id}`.
3. **Solver Portfolio & Selection:** Step Functions runs `repair_lns` (neighbourhood-widening repair) and `repair_full_hint` in parallel for default repairs (`full_resolve_hint` runs only on-demand via `compare=true` or during `static` solves), and `SelectBestFunction` selects the winner by `(violations == 0, fewest weighted moves, highest soft score)`. The winning strategy varies by run (both reach the same median moves; soft score decides the winner). End-to-end latency is bounded by the slower fallback branch (`repair_full_hint` `~0.87 s` solver time), giving `~2 s` end-to-end vs `~0.03 s` for `repair_lns` alone; a `repair_lns`-only fast path is future work.
4. **Deterministic Explanations:** On `INFEASIBLE`, `SolveFunction` runs `explain_infeasibility()` (CP-SAT assumption literals + deletion-filter core shrink + single-constraint relaxation checks) and attaches the plain-language explanation to the job record.
