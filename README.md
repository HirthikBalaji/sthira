# Sthira

**Sthira** is a winter-wedding seating engine that keeps a seating plan stable when RSVPs change late, and explains exactly why in plain language when no valid plan exists.

> **User story:** A family is planning a winter wedding with 400 guests. Grandparents must sit away from the draught near the doors, a wheelchair user needs an accessible table, two uncles must be kept apart, and families keep RSVPing late. Today a planner re-does the seating by hand and half the guests get shuffled.

Sthira combines venue-geometry constraints (draught zones, heater zones, wheelchair-accessible clearance paths), move-count minimisation as a first-class objective during repair, and deterministic core-shrinking infeasibility explanations, backed by an honest benchmark.

## Current Status

- **Completed:** Phase 0 (Scaffold), Phase 1 (Domain Model, Geometry, Independent Validator, Synthetic Generator), Phase 2 (Static CP-SAT Solve at Scale + Worker/800-Guest Follow-up), Phase 3 (Events, LNS & Lexicographic Repair, Baselines, 20-Seed Gate).
- **Upcoming:** Phase 4 (AWS SAM + Step Functions + Lambda + DynamoDB), Phase 5 (Infeasibility Explanations), Phase 6 (React + SVG Floor Plan UI), Phase 7 (Full 50-Seed Benchmark & Pareto Plots), Phase 8 (Final Docs & Demo Script).

## Measured Results (Phases 2–3, Local)

### Phase 3 Repair Gate (`results/phase3_gate.json`)
Measured across **20 seeded 400-guest instances × 5 sequential change events (100 events total)** at `num_workers = 2`, `time_limit_s = 9.0` (long-run reference: `full_resolve` at `15.0 s`, `4` workers):

| Method | Successes / 100 | Failures / Timeouts | Validator Violations | Guests Moved (med / p95) | Soft Gap vs Ref (med) | Latency p50 / p95 (s) |
| --- | --- | --- | --- | --- | --- | --- |
| `repair_lns` | 100 / 100 | 0 | 0 | 0.0 / 8.05 | 44.32 | 0.044 / 0.074 |
| `repair_full_hint` | 100 / 100 | 0 | 0 | 0.0 / 8.05 | 44.30 | 1.650 / 2.604 |
| `full_resolve` | 100 / 100 | 0 | 0 | 381.0 / 391.05 | 54.46 | 9.661 / 10.132 |
| `greedy_insertion` | 96 / 100 | 4 | 5 | 0.0 / 8.00 | 41.96 | 0.042 / 0.066 |
| `local_swap` | 96 / 100 | 4 | 5 | 0.0 / 8.00 | 41.96 | 0.190 / 0.290 |

### Phase 2 Static Scaling (`results/phase2_scaling.json`)
- **400 guests (10 seeds, `num_workers = 4`, `time_limit_s = 8.0`):** 10/10 `FEASIBLE`, `0` violations, solve time `8.482–9.258 s` (median `9.166 s`).
- **400 guests worker scaling (`time_limit_s = 8.0`, 10 seeds):** `num_workers = 1` timed out (`UNKNOWN: 10`), while `num_workers = 2` succeeded `10/10` (first feasible median `6.641 s`, `0` violations).
- **800 guests (5 seeds, `num_workers = 4`, `time_limit_s = 60.0`):** 5/5 `FEASIBLE`, `0` violations, first feasible `17.704–30.529 s` (at `time_limit_s = 8.0`, all 10 seeds returned `UNKNOWN`).

*(Full 50-seed benchmark, ablations, and Pareto plots will be generated in Phase 7.)*

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/DECISIONS.md](docs/DECISIONS.md). (AWS Step Functions + Lambda + DynamoDB deployment in Phase 4.)

## AWS Services Used (Target Architecture, Phase 4+)

| Service | Role |
| --- | --- |
| API Gateway (HTTP API) | Async job submission (`POST /jobs`), status polling (`GET /jobs/{id}`), plan versions |
| AWS Lambda (zip + container image) | API handlers (`api`), CP-SAT solver portfolio worker (`solve`), candidate selector (`select_best`) |
| AWS Step Functions (Standard) | Parallel strategy portfolio (`repair_lns`, `repair_full_hint`, `full_resolve`) |
| Amazon DynamoDB | `Jobs` and `PlanVersions` tables |
| Amazon CloudWatch | Structured JSON logs (with `job_id` correlation) and custom metrics |
| AWS Amplify Hosting | React + TypeScript frontend hosting |

## Quickstart (Local, No AWS Account Required)

```bash
# Create Python 3.12 virtualenv and install pinned dependencies
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev,bench]"

# Run linter, typechecker, and tests
.venv/bin/ruff check solver tests bench
.venv/bin/mypy solver tests bench
.venv/bin/pytest -q

# Generate and solve a 400-guest synthetic wedding instance
.venv/bin/python -m solver.cli generate --n-guests 400 --seed 42 --out results/demo_instance.json
.venv/bin/python -m solver.cli solve --instance results/demo_instance.json --out results/demo_plan.json
```

## Repository Map

- `solver/`: Pure Python 3.12 seating model, geometry, independent validator, generator, events, LNS repair, baselines, CLI.
- `bench/`: Scaling & gate measurement scripts (`phase2_measure.py`, `phase2_followup.py`, `phase3_gate.py`).
- `lambdas/`: AWS Lambda handlers (Phase 4).
- `infra/`: AWS SAM (`template.yaml`) and Step Functions definition (Phase 4).
- `web/`: React + Vite + TypeScript frontend with SVG floor plan (Phase 6).
- `tests/`: Unit and property-based (`hypothesis`) tests.
- `docs/`: Architecture, benchmark report, design decisions (`DECISIONS.md`), submission writeup, demo script.
- `results/`: Generated JSON/PNG outputs from real runs.

## Limitations and Honest Weaknesses

- **800-guest static solve latency:** At ~48k variables, CP-SAT needs `17.7–30.5 s` just to find its first feasible incumbent and times out at `8 s`.
- **Single-threaded CP-SAT:** At 400 guests, `num_workers = 1` fails to find a feasible solution within `8 s` (`10/10 UNKNOWN`), requiring `>= 2` vCPUs.
- **Loose dual bounds:** At 200+ guests, the sparse-affinity linearization produces a loose LP relaxation bound, so quality gaps are measured against a long-run reference rather than a proven optimum.

## AI Coding Tools Used

- Built with assistance from Antigravity (Google DeepMind) for scaffolding, implementation, tests, and documentation.

## Third-Party Credits

See [NOTICE.md](NOTICE.md).

## Individual Contributions

- *(To be filled in by team member / student before submission.)*
