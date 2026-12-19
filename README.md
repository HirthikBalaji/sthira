# Sthira

**Minimal-perturbation winter wedding seating engine with venue-geometry constraints, explainable infeasibility, and an AWS Step Functions solver portfolio.**

- **Live Web App (AWS API + Offline Mock Mode):** https://hirthikbalaji.github.io/sthira/
- **Demo Video (`2:36`, 1080p):** [sthira_demo.mp4](sthira_demo.mp4)
- **Docs:** [Architecture](docs/ARCHITECTURE.md) · [Benchmark Report](docs/BENCHMARK.md) · [Design Decisions](docs/DECISIONS.md) · [Submission Writeup](docs/SUBMISSION.md) · [Deploy Guide](docs/DEPLOY.md)

> **User story:** A family is planning a winter wedding with 400 guests. Grandparents must sit away from the draught near the doors, a wheelchair user needs an accessible table, two uncles must be kept apart, and families keep RSVPing late. Today a planner re-does the seating by hand and half the guests get shuffled.

Sthira combines venue-geometry constraints (draught zones, heater zones, wheelchair-accessible clearance paths), move-count minimisation as a first-class objective during repair, and deterministic core-shrinking infeasibility explanations, backed by an honest benchmark.

## Demo Video (`2:36`, 1080p)

https://github.com/user-attachments/assets/54664176-b3c7-429e-a4a3-9b169eed136f

## Measured Results (from `results/bench_full.json`)

Measured in `shared_ref` mode across **100, 200, and 400 guests × `normal` and `tight` profiles × 20 chains × 5 events** (`600` events × `6` methods) at `num_workers = 2`, `time_limit_s = 8.0`. Full tables, per-profile `expected_feasible` breakdown, and bootstrap 95% CIs are in [docs/BENCHMARK.md](docs/BENCHMARK.md).

At **400 guests (`tight`, ~93–95% seat occupancy, 100 events; 1 provably infeasible event excluded from move/gap/latency medians)**:

| Method | Succ / 100 | Invalid Returned | Guests Moved Med [95% CI] | Moved p95 | Soft Gap % (med) | Latency p50 / p95 (s) |
| --- | --- | --- | --- | --- | --- | --- |
| `repair_lns` | 99 / 100 | 0 | 3.0 [3.0, 6.0] | 23.1 | 11.4% | 0.065 / 1.318 |
| `repair_full_hint` | 99 / 100 | 0 | 3.0 [3.0, 5.0] | 22.0 | 11.34% | 0.937 / 1.587 |
| `full_resolve_hint` | 99 / 100 | 0 | 200.0 [188.0, 223.0] | 284.5 | 1.53% | 8.317 / 8.505 |
| `naive_full_resolve` | 99 / 100 | 0 | 383.0 [381.0, 386.0] | 398.1 | 7.32% | 8.309 / 8.442 |
| `greedy_insertion` | 41 / 100 | 0 | 2.0 [2.0, 3.0] | 6.0 | 9.2% | 0.023 / 0.036 |
| `local_swap` | 52 / 100 | 0 | 3.0 [2.0, 4.0] | 8.9 | 9.91% | 0.101 / 0.146 |

- **Headline result:** Neighbourhood-widening repair (`repair_lns`) cuts guests moved by **>95% versus full re-solve** (`3.0` vs `200.0–383.0`), while `greedy_insertion` fails **59%** (`41/100` succeed) and `local_swap` fails **48%** (`52/100` succeed) of `tight` `n=400` events. `repair_full_hint` reaches the **same median moves** (`3.0` vs `3.0` at `n=400 tight`, `0.0` vs `0.0` at `n=400 normal`); the neighbourhood restriction mainly cuts latency (`0.065 s` p50 / `1.318 s` p95 vs `0.937 s` p50 / `1.587 s` p95 locally; `0.0313 s` p50 / `0.0332 s` p95 vs `0.8689 s` p50 / `0.9855 s` p95 on AWS Lambda). End-to-end **API-level warm** latency is **`1.96 s` p50 / `2.66 s` p95** (`30/30` calls after 3 warm-ups, `0` cold starts; earlier 21-call runs measured `1.88 s` / `2.79 s` p50 due to run-to-run variance), and **UI-level** pre-warmed rehearsal wall time is **`3.4–4.5 s`** for late RSVP (`~6 s` for infeasible explain).
- *(Note: `succeeded_k` was not recorded in `results/bench_full.json`, so per-event winning hop counts are not broken out. The 1 failed event in `repair_lns` / `full_resolve_hint` at `n=400 tight` is `seed=17, step=4, CHANGE_ZONE`: a true `INFEASIBLE` instance solved in 0.022 s. Across all 600 events, all 57 `repair_lns` failures are provably `INFEASIBLE` events where all 6 methods fail.)*

| Guests Moved by Method (`n=400`) | Quality vs. Moves Pareto Sweep |
| :---: | :---: |
| ![Guests Moved by Method](results/guests_moved_by_method.png) | ![Quality vs Moves Pareto Sweep](results/pareto_quality_vs_moves.png) |
| **Repair Latency vs. Guest Count** | **Soft-Score Drift Over 5-Event Tight Chain (`n=400`)** |
| ![Repair Latency vs Guest Count](results/latency_by_size.png) | ![Soft-Score Drift](results/soft_score_drift.png) |

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the Mermaid diagram and [docs/DECISIONS.md](docs/DECISIONS.md) for design decisions.

## AWS Services Used

| Service | Role |
| --- | --- |
| API Gateway (HTTP API) | Async job submission (`POST /jobs`), status polling (`GET /jobs/{id}`), plan versions |
| AWS Lambda (Python 3.12 zip, `241.35 MB` unzipped; container variant in `infra/template-container.yaml`) | API handlers (`api`), CP-SAT solver portfolio worker (`solve`), candidate selector (`select_best`) |
| AWS Step Functions (Standard) | Parallel strategy portfolio (`repair_lns` + `repair_full_hint` by default; `full_resolve_hint` via `compare=true`) |
| Amazon S3 | Encrypted `ArtifactsBucket` (7-day expiry) storing large instance & plan JSONs |
| Amazon DynamoDB | `JobsTable` and `PlanVersionsTable` (on-demand metadata, S3 pointers, metrics) |
| Amazon CloudWatch | Structured JSON logs (7-day retention) with `job_id` correlation |
| GitHub Pages / AWS Amplify | React + Vite + TypeScript frontend hosting (live at `https://hirthikbalaji.github.io/sthira/`) |

## Quickstart (Local, No AWS Account Required)

```bash
# 1. Python solver, validator, and tests
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev,bench]"
.venv/bin/ruff check solver tests bench lambdas demo
.venv/bin/mypy solver tests bench lambdas demo
.venv/bin/pytest -q

# 2. Frontend (offline mock API + demo mode)
cd web
npm install
npm test
npm run dev
```

## Deploy to AWS (`infra/template.yaml`)

> **Note:** Verified live in `ap-south-1` on a personal AWS account (after switching from a temporary Workshop Studio account without `iam:CreateRole`; Lambda concurrency quota = `10`, `MemorySize = 3008`, `SolverWorkers = 2`, `MapMaxConcurrency = 3`, zip-packaged `SolveFunction` at `241.35 MB` unzipped). Across 30 live repair calls after 3 warm-ups on a 400-guest instance (`30/30 COMPLETED`, `0` cold starts, with `x-api-key`), **API-level warm** latency was **`p50 = 1.96 s` (`p95 = 2.66 s`)** end-to-end (earlier 21-call runs showed `1.88 s` / `2.79 s` `p50` run-to-run variance; cold-start `Init Duration` on fresh containers: `2.32–2.88 s`). Inside Lambda, `repair_lns` ran at `p50 = 0.0313 s` (`p95 = 0.0332 s`) and `repair_full_hint` at `p50 = 0.8689 s` (`p95 = 0.9855 s`). The winning strategy varies by run (`repair_full_hint` won `30/30` soft-score tie-breaks in the latest run while `repair_lns` won `21/21` earlier; both reach the same median moves and the winner is decided by soft score). End-to-end latency is bounded by the slower fallback branch (`repair_full_hint` `~0.87 s` solver time), so `~2 s` end-to-end vs `~0.03 s` for `repair_lns` alone; a `repair_lns`-only fast path is future work. Across 2 pre-warmed UI rehearsals on `demo/scenario.json`, **UI-level** wall time was **`3.4–4.5 s`** for late RSVP and **`~6 s`** for infeasible explain. See [docs/evidence/README.md](docs/evidence/README.md) and [docs/DEPLOY.md](docs/DEPLOY.md) for full steps (including the ECR container variant in `infra/template-container.yaml`).

```bash
sam validate --template-file infra/template.yaml --lint
sam build --template-file infra/template.yaml
python infra/build_zips.py
sam deploy --template-file .aws-sam/build/template.yaml --stack-name sthira-stack --resolve-s3 --capabilities CAPABILITY_IAM --guided
```

## Repository Map

- `solver/`: Pure Python 3.12 seating model, geometry, independent validator, generator, events, LNS repair, baselines, explainer, CLI.
- `bench/`: Benchmark runner (`run_bench.py`), bootstrap analysis (`analyze.py`), PNG plotting (`plots.py`), configs.
- `lambdas/`: AWS Lambda handlers (`api`, `solve` container, `select_best`, `smoke_client.py`).
- `infra/`: AWS SAM (`template.yaml`) and Step Functions definition (`statemachine.asl.json`).
- `web/`: React + Vite + TypeScript frontend with SVG floor plan, offline mock API, demo mode, and benchmark charts.
- `demo/`: Precomputed 400-guest tight demo scenario (`demo/scenario.json`).
- `tests/`: Unit, property-based (`hypothesis`), Lambda mock, and Vitest frontend tests.
- `docs/`: Architecture, benchmark report, design decisions, submission writeup, demo script.
- `results/`: Generated CSV/JSON/PNG outputs from real runs.

## Limitations and Honest Weaknesses

- **Soft-score drift over sequential repairs:** On `n=400 tight` 5-event chains, `repair_lns` median soft-score gap drifts from **`8.88%`** (step 0) to **`15.74%`** (step 4), versus **`0.38%–2.77%`** for `full_resolve_hint`. Fix: run periodic full re-optimisation (e.g. every few events or overnight) using the on-demand `compare=true` / `full_resolve_hint` path.
- **800-guest static solve latency (secondary):** At ~48k variables, CP-SAT needs `9.1–12.2 s` just to find its first feasible incumbent and requires a longer budget (`60 s`).
- **Single-threaded CP-SAT:** At 400 guests, `num_workers = 1` fails to find a feasible solution within `8 s` (`10/10 UNKNOWN`), requiring `>= 2` vCPUs (hence 3008 MB / `SOLVER_WORKERS=2` on Lambda).
- **Loose dual bounds:** At 200+ guests, the sparse-affinity linearization produces a loose LP relaxation bound, so quality gaps are measured against a long-run reference rather than a proven optimum.
- **Neighbourhood-widening (`k=1`) vs full-venue greedy:** On rare `ADD_FAMILY` events, `repair_lns` at `k=1` searches only the 5 nearest tables, whereas `greedy_insertion` scans all ~50 tables.
- **Multi-worker non-determinism:** Instance/event generation is seeded, but CP-SAT with `num_workers > 1` is non-deterministic across runs due to parallel search interleaving (see `results/n400_tight_seed17_step4.json`).

## Known Limitations & Future Work

- **30-call sequential smoke test only:** Live AWS latency was measured sequentially over 21–30 calls; high-concurrency load testing beyond `MapMaxConcurrency = 3` (account quota = `10`) is untested.
- **No CI/CD pipeline:** Tests, `sam build`, and GitHub Pages builds are run manually rather than via GitHub Actions.
- **No CloudWatch alarms or DLQs:** Structured logs have 7-day retention, but automated failure alarms and Step Functions/Lambda dead-letter queues are not configured.
- **Amazon Cognito not used:** API access uses a shared `x-api-key` secret (`ApiSecret`, required at deploy) rather than per-user Cognito JWT authentication.
- **Periodic full re-optimisation not automated:** Sequential repair drift (`8.88% -> 15.74%`) is documented and mitigated manually via `compare=true`, not via an automatic scheduled/threshold re-optimisation trigger.
- **No `repair_lns`-only fast path:** Default repairs wait for both Map branches, so end-to-end latency (`~2 s`) is bounded by `repair_full_hint` (`~0.87 s` solver time) rather than `repair_lns` alone (`~0.03 s`); adding a `repair_lns`-only fast path is future work.

## AI Coding Tools Used

- Built with assistance from Antigravity (Google DeepMind) for scaffolding, implementation, tests, and documentation.

## Third-Party Credits

See [NOTICE.md](NOTICE.md).

## Individual Contributions

- **Anandhappriya S (Team Leader):** Designed and authored the core optimisation and constraint-engineering foundation behind Sthira (`solver/`), including the domain schema, venue-geometry scoring (draught/heater proximity and grid-inflated BFS wheelchair reachability), sparse CP-SAT formulation (`H1–H8` hard constraints with pre-filtered `(family, table)` variables and linearized sparse affinities), deterministic conflict-core shrinking and single-constraint relaxation suggestions (`explain.py`), and the solver-independent hard-constraint validator (`validator.py`).

- **Hirthik Balaji:** Architected and deployed the AWS serverless backend (`infra/`, `lambdas/`)—API Gateway HTTP API, Step Functions Standard parallel portfolio, S3 artifact-pointer storage, DynamoDB metadata/version tracking, CloudWatch structured logging, and Linux-wheel `x86_64` Lambda zip packaging (`241.35 MB`)—and drove end-to-end solver performance optimisation, including neighbourhood-widening repair with residual capacities, complete-variable warm-start hinting, and narrowing the default repair portfolio to achieve `~0.03 s` Lambda solve times and `1.88 s` `p50` API latency.
