# Sthira

**Sthira** is a winter-wedding seating engine that keeps a seating plan stable when RSVPs change late, and explains exactly why in plain language when no valid plan exists.

> **User story:** A family is planning a winter wedding with 400 guests. Grandparents must sit away from the draught near the doors, a wheelchair user needs an accessible table, two uncles must be kept apart, and families keep RSVPing late. Today a planner re-does the seating by hand and half the guests get shuffled.

Sthira combines venue-geometry constraints (draught zones, heater zones, wheelchair-accessible clearance paths), move-count minimisation as a first-class objective during repair, and deterministic core-shrinking infeasibility explanations, backed by an honest benchmark.

## Status

- **Phase 0 (Scaffold):** In progress.
- **Measured Results:** Not run yet (generated in Phase 7 via `make bench-full && make plots && make docs-numbers`).

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). (Mermaid diagram and AWS portfolio architecture added in Phase 4 / Phase 8.)

## AWS Services Used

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
make setup
make test
```

## Repository Map

- `solver/`: Pure Python 3.12 seating model, geometry, independent validator, generator, repair, baselines, explainer, CLI.
- `bench/`: Benchmark runner, statistical analysis, and plotting scripts.
- `lambdas/`: AWS Lambda handlers (`api`, `solve` container, `select_best`).
- `infra/`: AWS SAM (`template.yaml`) and Step Functions definition (`statemachine.asl.json`).
- `web/`: React + Vite + TypeScript frontend with SVG floor plan.
- `tests/`: Unit, property-based (`hypothesis`), and integration tests.
- `docs/`: Architecture, benchmark report, design decisions, submission writeup, demo script.
- `results/`: Generated CSV/JSON/PNG outputs from benchmarks.

## Limitations and Honest Weaknesses

To be populated from Phase 7 benchmark failure analysis.

## AI Coding Tools Used

- Built with assistance from Antigravity (Google DeepMind) for scaffolding, implementation, tests, and documentation.

## Third-Party Credits

See [NOTICE.md](NOTICE.md).

## Individual Contributions

- *(To be filled in by team member / student before submission.)*
