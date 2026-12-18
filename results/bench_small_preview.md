# Sthira Benchmark Report

> **Generated automatically from benchmark results via `make docs-numbers`.**

## Methodology
- **Comparison mode:** `shared_ref` (all methods evaluated with `num_workers=2`, `time_limit_s=5.0`).
- **Sizes:** [100], **Profiles:** ['normal', 'tight'], **Chains per cell:** 2 × 3 events.
- **Uncertainty:** Medians with 1,000-resample bootstrap 95% confidence intervals.
- **Independent validator:** Every returned plan is verified outside CP-SAT.

## Results by Size, Profile, and Method

| Size | Profile | Method | Succ / Total | Invalid Ret | Moved Med [95% CI] | Moved p95 | Soft Gap % (med) | Time p50 (s) | Time p95 (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100 | normal | `full_resolve_hint` | 6 / 6 | 0 | 31.5 [19.0, 49.5] | 50.75 | 0.0% | 5.032 | 5.036 |
| 100 | normal | `greedy_insertion` | 3 / 6 | 0 | 0.0 [0.0, 0.0] | 0.0 | 0.0% | 0.003 | 0.005 |
| 100 | normal | `local_swap` | 3 / 6 | 0 | 0.0 [0.0, 0.0] | 0.0 | 0.0% | 0.02 | 0.02 |
| 100 | normal | `naive_full_resolve` | 6 / 6 | 0 | 56.0 [44.0, 64.0] | 64.0 | 0.39% | 5.022 | 5.024 |
| 100 | normal | `repair_full_hint` | 6 / 6 | 0 | 2.0 [0.0, 8.0] | 9.0 | 5.99% | 0.036 | 0.046 |
| 100 | normal | `repair_lns` | 6 / 6 | 0 | 2.0 [0.0, 8.0] | 9.0 | 5.99% | 0.017 | 0.059 |
| 100 | tight | `full_resolve_hint` | 3 / 6 | 0 | 57.0 [23.0, 71.0] | 69.6 | 0.0% | 0.331 | 1.002 |
| 100 | tight | `greedy_insertion` | 1 / 6 | 0 | 7.0 [7.0, 7.0] | 7.0 | 2.46% | 0.002 | 0.003 |
| 100 | tight | `local_swap` | 3 / 6 | 0 | 7.0 [6.0, 10.0] | 9.7 | 10.48% | 0.01 | 0.02 |
| 100 | tight | `naive_full_resolve` | 3 / 6 | 0 | 37.0 [37.0, 41.0] | 40.6 | 0.0% | 0.451 | 1.281 |
| 100 | tight | `repair_full_hint` | 3 / 6 | 0 | 6.0 [6.0, 7.0] | 6.9 | 15.71% | 0.015 | 0.08 |
| 100 | tight | `repair_lns` | 3 / 6 | 0 | 6.0 [6.0, 7.0] | 6.9 | 2.62% | 0.009 | 0.055 |

## Failure Cases and Weaknesses

- Total failed/timed-out method runs: **26** (breakdown: {'greedy_insertion': 8, 'local_swap': 6, 'repair_lns': 3, 'repair_full_hint': 3, 'full_resolve_hint': 3, 'naive_full_resolve': 3}).
  - `n=100`, `normal`, seed=0, step=2, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=0, step=2, method=`local_swap`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=0, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=0, method=`local_swap`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=1, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `normal`, seed=1, step=1, method=`local_swap`, status=`INFEASIBLE`
  - `n=100`, `tight`, seed=0, step=1, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `tight`, seed=0, step=2, method=`greedy_insertion`, status=`INFEASIBLE`
  - `n=100`, `tight`, seed=1, step=0, method=`repair_lns`, status=`INFEASIBLE`
  - `n=100`, `tight`, seed=1, step=0, method=`repair_full_hint`, status=`INFEASIBLE`
