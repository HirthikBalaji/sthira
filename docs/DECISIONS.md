# Design Decisions

Every non-obvious design choice is recorded here with its alternatives and rationale.

---

## D1. Draught and Heater Score Decay
- **Decision:** Use monotonic exponential decay `exp(-d / 5.0)` for `draught_score` (using minimum distance to any `draught` polygon or `entrance`) and `exp(-d / 6.0)` for `heater_score` (distance to `heater` polygons).
- **Alternatives:** Linear clamp `max(0, 1 - d / R)` or inverse-square decay.
- **Reason:** Exponential decay is smooth, strictly monotonic in `[0, 1]`, never hits a hard zero discontinuity, and aligns naturally with `draught_threshold = 0.3` (tables within ~6.0 m of a draught source exceed 0.3).

## D2. Wheelchair Reachability Grid Inflation (`clearance / 2`)
- **Decision:** Inflate obstacles and tables by `wheelchair_clearance_m / 2.0` on the `grid_resolution_m` occupancy grid, then run 4-connected BFS from entrance cells.
- **Alternatives:** Inflating by full `wheelchair_clearance_m` on all obstacles/tables, or continuous visibility-graph planning.
- **Reason:** Inflating both sides of an aisle by `clearance / 2` means a grid cell centre is passable if and only if the clear gap between obstacle/table edges is `>= wheelchair_clearance_m`. Grid BFS is simple, deterministic, and independent of CP-SAT.

## D3. Integer Move Weights
- **Decision:** Compute per-family `move_cost` as an integer sum over members (`1` default, `2` for elders, `3` for wheelchair users).
- **Alternatives:** Floating-point move weights scaled by `1000`.
- **Reason:** CP-SAT operates natively on integer linear expressions without rounding drift, keeping lexicographic two-phase repair exact.

## D4. Greedy Feasible Hint for Static CP-SAT Solve
- **Decision:** Generate a constructive greedy hint (ordering `must_together` groups by fixed pins, wheelchair, cold-sensitivity, and seat demand) when no `hint_plan` is provided to `solve_static`.
- **Alternatives:** Running CP-SAT cold without a hint, or zone/side decomposition.
- **Reason:** Without a hint, CP-SAT timed out at 5 s (`UNKNOWN`) on 400- and 800-guest instances (12k–45k variables). With the greedy hint, CP-SAT starts from a validator-clean incumbent and optimizes soft objectives within the time budget.

## D5. Quality Gap Against Best-Known Long-Run Reference
- **Decision:** In benchmarks, compute soft-score quality gap against a best-known long-run `full_resolve` reference rather than CP-SAT's `BestObjectiveBound()`.
- **Alternatives:** Reporting optimality gap using CP-SAT's dual bound.
- **Reason:** At 200+ guests, the `z[e,t] <= x[a,t], z[e,t] <= x[b,t]` linearization for sparse affinity edges has a weak LP relaxation, so CP-SAT's dual bound remains loose (e.g. ~14.9k vs ~303 at 400 guests). Comparing against a long-run reference gives an honest, informative measure of solution quality.
