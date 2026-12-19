# Sthira — Submission Writeup

## The Problem
Planning a 400-guest winter wedding involves hard physical and social constraints: families cannot be split, wheelchair users need accessible tables with >= 1.2 m aisle clearance (counting as 2 seat-equivalents), cold-sensitive elders must sit away from door draughts, and conflicting relatives must stay >= 6 m apart. When late RSVPs, dropouts, or blocked tables arrive days before the event, re-solving from scratch shuffles most of the room, invalidating place cards and table groups. When no valid plan exists, planners are left guessing which constraints conflict.

## What We Built
Sthira combines venue-geometry constraint modelling, minimal-perturbation Large Neighbourhood Search (LNS) repair, and deterministic infeasibility explanations—backed by an independent validator (outside CP-SAT) and an honest benchmark:
- **Geometry & Independent Validator (`solver/geometry.py`, `solver/validator.py`):** Computes monotonic draught/heater scores and wheelchair reachability via BFS on an obstacle- and table-inflated grid (`clearance / 2`). Every plan is verified independently for 0 hard violations (H1–H8).
- **LNS & Lexicographic Repair (`solver/repair.py`):** Frees only affected families and their k-hop neighbourhood, building a smaller CP-SAT subproblem with residual table capacities. It first minimizes integer weighted moves (weighted higher for elders and wheelchair users), then maximizes soft affinities and heater proximity.
- **Explainable Infeasibility (`solver/explain.py`):** Uses CP-SAT assumption literals and a time-budgeted deletion filter to extract a (near-)minimal conflict core, renders plain-English explanations, and tests single-constraint relaxations.
- **Measured Results (`results/bench_full.json`):** Across 100 events on 400-guest tight venues (95% occupancy, 2 workers), `repair_lns` succeeded 99/100 times (1 true infeasible) with 0 violations, moving a median of **3.0 guests** (p95 **23.1**) in **0.065 s** p50, compared to `full_resolve_hint` moving **200.0 guests** (`8.317 s` p50) and `naive_full_resolve` moving **383.0 guests**, while `greedy_insertion` succeeded only 41/100 times.

## Where AWS Fits
Sthira runs on AWS using **API Gateway (HTTP API)**, **Lambda** (Python 3.12 zip handlers + a 281 MB x86_64 OR-Tools container image), **Step Functions (Standard)** running a parallel strategy portfolio (`repair_lns`, `repair_full_hint`, `full_resolve_hint`), **S3** for encrypted instance/plan JSON storage, **DynamoDB** (`JobsTable`, `PlanVersionsTable`), **CloudWatch** structured logs, and **React + Vite + TypeScript** (`web/`).
