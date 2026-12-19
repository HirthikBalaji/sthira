# Sthira Benchmark Report

> **Generated automatically from benchmark results via `make docs-numbers`.**

## Methodology
- **Comparison mode:** `shared_ref` (all methods evaluated with `num_workers=2`, `time_limit_s=8.0`).
- **Sizes:** [100, 200, 400], **Profiles:** ['normal', 'tight'], **Chains per cell:** 20 × 5 events (`600` events × `6` methods).
- **Uncertainty:** Medians with 1,000-resample bootstrap 95% confidence intervals.
- **Independent validator:** Every returned plan is verified outside CP-SAT.
- **Multi-worker non-determinism:** Instance and event generation are seeded, but CP-SAT with `num_workers > 1` (used for `init` with `num_workers=4` and benchmark runs with `num_workers=2`) is non-deterministic across runs due to parallel search interleaving. For example, at `n=400 tight seed=17 step=4`, a different initial incumbent shifts which table `CHANGE_ZONE` hits (saved in `results/n400_tight_seed17_step4.json`).
- **Infeasible events excluded from performance comparison:** In `results/bench_full.json`, all 600 benchmark events carried `generator_expected_feasible=True` (the generator's heuristic guess, not a solver-verified label). Under `tight` occupancy (`93%` fill), `57` of the `300` `tight` events became provably `INFEASIBLE` (**no valid plan exists**), and every method failed on those exact same `57` events (`0/57` solved by any method). Every event with a valid plan (`543 / 600`: `300 / 300` `normal`, `243 / 243` `tight`) was solved by all four CP-SAT repair/resolve methods (`repair_lns`, `repair_full_hint`, `full_resolve_hint`, `naive_full_resolve`), and every other event was reported `INFEASIBLE`. Infeasible events are excluded from the moves, soft-gap, and latency medians/CIs below.
- **Neighbourhood-widening repair (`repair_lns`) vs `repair_full_hint`:** `repair_full_hint` reaches the **same median moves** as `repair_lns` (`3.0` vs `3.0` at `n=400 tight`, `0.0` vs `0.0` at `n=400 normal`). Restricting variables to the k-hop neighbourhood primarily cuts latency: locally at `n=400 tight`, `repair_lns` achieves **`0.065 s` p50 / `1.318 s` p95** vs **`0.937 s` p50 / `1.587 s` p95** for `repair_full_hint` (and on AWS Lambda across 30 warm calls, `0.0313 s` p50 / `0.0332 s` p95 vs `0.8689 s` p50 / `0.9855 s` p95). In the deployed 2-branch portfolio, the winning strategy varies by run (both reach the same median moves; the winner is decided by soft score), and end-to-end latency (`~2 s`) is bounded by the slower `repair_full_hint` branch (`~0.87 s` solver time) vs `~0.03 s` for `repair_lns` alone (a `repair_lns`-only fast path is future work). Note: `succeeded_k` was **not** recorded in `results/bench_full.json`, so per-event winning hop counts (`k=1..full`) are not broken out in these tables.

## Heuristic Success Rates on Solver-Feasible Events (Infeasible Events Listed Separately)

| Size | Profile | Solver-Feasible Events | No Valid Plan Exists (`INFEASIBLE`) | `local_swap` | `greedy_insertion` |
| --- | --- | --- | --- | --- | --- |
| 100 | normal | 100 | 0 | 93 / 100 (93.0%) | 84 / 100 (84.0%) |
| 100 | tight | 49 | 51 | 30 / 49 (61.2%) | 15 / 49 (30.6%) |
| 200 | normal | 100 | 0 | 96 / 100 (96.0%) | 92 / 100 (92.0%) |
| 200 | tight | 95 | 5 | 47 / 95 (49.5%) | 29 / 95 (30.5%) |
| 400 | normal | 100 | 0 | 99 / 100 (99.0%) | 99 / 100 (99.0%) |
| 400 | tight | 99 | 1 | 52 / 99 (52.5%) | 41 / 99 (41.4%) |

## Soft-Score Drift Over Sequential Repairs (`n=400`, `tight`)
- `repair_lns` median soft-score gap drifts from **`8.88%`** (step 0) -> `10.39%` -> `13.27%` -> `14.1%` -> **`15.74%`** (step 4) over a 5-event `tight` chain, versus **`0.38%–2.77%`** for `full_resolve_hint` (`0.38%`, `1.54%`, `2.68%`, `2.77%`, `1.39%`). Mitigated in practice by periodic full re-optimisation (see `results/soft_score_drift.png`).

## Results by Size, Profile, and Method

| Size | Profile | Method | Succ / Total | Invalid Ret | Moved Med [95% CI] | Moved p95 | Soft Gap % (med) | Time p50 (s) | Time p95 (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100 | normal | `full_resolve_hint` | 100 / 100 | 0 | 43.5 [38.0, 48.0] | 69.0 | 0.0% | 8.027 | 8.055 |
| 100 | normal | `greedy_insertion` | 84 / 100 | 0 | 0.0 [0.0, 0.0] | 2.85 | 0.8% | 0.003 | 0.004 |
| 100 | normal | `local_swap` | 93 / 100 | 0 | 0.0 [0.0, 0.0] | 6.0 | 3.69% | 0.018 | 0.021 |
| 100 | normal | `naive_full_resolve` | 100 / 100 | 0 | 54.0 [49.5, 59.0] | 78.05 | 0.0% | 8.026 | 8.038 |
| 100 | normal | `repair_full_hint` | 100 / 100 | 0 | 0.0 [0.0, 0.0] | 6.1 | 3.71% | 0.036 | 0.059 |
| 100 | normal | `repair_lns` | 100 / 100 | 0 | 0.0 [0.0, 0.0] | 6.1 | 3.71% | 0.003 | 0.051 |
| 100 | tight | `full_resolve_hint` | 49 / 100 | 0 | 56.0 [47.0, 66.0] | 84.2 | 0.0% | 0.061 | 8.032 |
| 100 | tight | `greedy_insertion` | 15 / 100 | 0 | 0.0 [0.0, 0.0] | 2.2 | 13.49% | 0.002 | 0.004 |
| 100 | tight | `local_swap` | 30 / 100 | 0 | 3.0 [0.0, 5.0] | 10.0 | 16.75% | 0.017 | 0.021 |
| 100 | tight | `naive_full_resolve` | 49 / 100 | 0 | 63.0 [59.0, 71.0] | 86.8 | 0.0% | 0.06 | 8.035 |
| 100 | tight | `repair_full_hint` | 49 / 100 | 0 | 4.0 [2.0, 6.0] | 16.8 | 19.39% | 0.028 | 0.062 |
| 100 | tight | `repair_lns` | 49 / 100 | 0 | 4.0 [2.0, 7.0] | 21.0 | 18.54% | 0.018 | 0.092 |
| 200 | normal | `full_resolve_hint` | 100 / 100 | 0 | 69.5 [60.0, 78.0] | 131.15 | 0.0% | 8.083 | 8.18 |
| 200 | normal | `greedy_insertion` | 92 / 100 | 0 | 0.0 [0.0, 0.0] | 5.9 | 1.84% | 0.006 | 0.014 |
| 200 | normal | `local_swap` | 96 / 100 | 0 | 0.0 [0.0, 0.0] | 7.25 | 2.01% | 0.038 | 0.067 |
| 200 | normal | `naive_full_resolve` | 100 / 100 | 0 | 170.0 [167.0, 174.5] | 189.1 | 1.15% | 8.079 | 8.185 |
| 200 | normal | `repair_full_hint` | 100 / 100 | 0 | 0.0 [0.0, 0.0] | 7.05 | 2.22% | 0.163 | 0.343 |
| 200 | normal | `repair_lns` | 100 / 100 | 0 | 0.0 [0.0, 0.0] | 8.0 | 2.05% | 0.009 | 0.047 |
| 200 | tight | `full_resolve_hint` | 95 / 100 | 0 | 119.0 [107.0, 127.0] | 169.2 | 0.03% | 8.069 | 8.11 |
| 200 | tight | `greedy_insertion` | 29 / 100 | 0 | 0.0 [0.0, 2.0] | 5.2 | 10.77% | 0.005 | 0.011 |
| 200 | tight | `local_swap` | 47 / 100 | 0 | 2.0 [0.0, 5.0] | 10.0 | 12.39% | 0.037 | 0.06 |
| 200 | tight | `naive_full_resolve` | 95 / 100 | 0 | 170.0 [165.0, 174.0] | 191.3 | 2.0% | 8.069 | 8.134 |
| 200 | tight | `repair_full_hint` | 95 / 100 | 0 | 5.0 [3.0, 6.0] | 17.0 | 17.69% | 0.167 | 0.312 |
| 200 | tight | `repair_lns` | 95 / 100 | 0 | 6.0 [3.0, 8.0] | 24.2 | 20.09% | 0.039 | 0.383 |
| 400 | normal | `full_resolve_hint` | 100 / 100 | 0 | 139.5 [121.97, 150.51] | 235.5 | 0.76% | 8.326 | 8.497 |
| 400 | normal | `greedy_insertion` | 99 / 100 | 0 | 0.0 [0.0, 0.0] | 7.0 | 5.16% | 0.021 | 0.036 |
| 400 | normal | `local_swap` | 99 / 100 | 0 | 0.0 [0.0, 0.0] | 7.0 | 5.16% | 0.093 | 0.13 |
| 400 | normal | `naive_full_resolve` | 100 / 100 | 0 | 376.0 [374.0, 379.0] | 392.05 | 5.75% | 8.318 | 8.485 |
| 400 | normal | `repair_full_hint` | 100 / 100 | 0 | 0.0 [0.0, 0.0] | 7.0 | 5.3% | 0.832 | 1.235 |
| 400 | normal | `repair_lns` | 100 / 100 | 0 | 0.0 [0.0, 0.0] | 7.0 | 5.28% | 0.026 | 0.062 |
| 400 | tight | `full_resolve_hint` | 99 / 100 | 0 | 200.0 [188.0, 223.0] | 284.5 | 1.53% | 8.317 | 8.505 |
| 400 | tight | `greedy_insertion` | 41 / 100 | 0 | 2.0 [2.0, 3.0] | 6.0 | 9.2% | 0.023 | 0.036 |
| 400 | tight | `local_swap` | 52 / 100 | 0 | 3.0 [2.0, 4.0] | 8.9 | 9.91% | 0.101 | 0.146 |
| 400 | tight | `naive_full_resolve` | 99 / 100 | 0 | 383.0 [381.0, 386.0] | 398.1 | 7.32% | 8.309 | 8.442 |
| 400 | tight | `repair_full_hint` | 99 / 100 | 0 | 3.0 [3.0, 5.0] | 22.0 | 11.34% | 0.937 | 1.587 |
| 400 | tight | `repair_lns` | 99 / 100 | 0 | 3.0 [3.0, 6.0] | 23.1 | 11.4% | 0.065 | 1.318 |

## 800-Guest Static Scaling (Longer Time Limit)

| Seed | Status | Solve Time (s) | First Feasible (s) | Objective | Violations |
| --- | --- | --- | --- | --- | --- |
| 0 | FEASIBLE | 67.558 | 11.515 | 898.55 | 0 |
| 1 | FEASIBLE | 62.614 | 12.156 | 1022.96 | 0 |
| 2 | FEASIBLE | 62.299 | 10.966 | 941.36 | 0 |
| 3 | FEASIBLE | 62.828 | 9.815 | 956.65 | 0 |
| 4 | FEASIBLE | 61.93 | 9.116 | 995.51 | 0 |

## Failure Cases and Weaknesses

- Total failed/timed-out method runs: **651** (breakdown: {'greedy_insertion': 240, 'local_swap': 183, 'repair_lns': 57, 'repair_full_hint': 57, 'full_resolve_hint': 57, 'naive_full_resolve': 57}).
  - `n=100`, `normal`, seed=0, step=2, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=0, step=2, method=`local_swap`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=0, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=0, method=`local_swap`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=1, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=3, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=3, method=`local_swap`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=4, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=4, method=`local_swap`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=3, step=3, method=`greedy_insertion`, status=`INFEASIBLE`
