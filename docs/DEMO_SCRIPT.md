# Sthira — Demo Video Script (~2:45, < 3:00 limit)

## Repeatable Demo Data & Live AWS Measurements
- **Seed & Scenario:** `demo/scenario.json` (`seed = 42`, `n_guests = 400`, `tight` profile `fill_ratio = 0.93`, precomputed initial plan `v1`).
- **Late RSVP (`F_DEMO_LATE`, 6 guests, 1 cold-sensitive elder):**
  - Default 2-branch AWS repair (`repair_lns` + `repair_full_hint`): `repair_lns` moves **3 guests** in **1.2 s** (`1.198 s`) solver time (typical events take **~0.03 s** on Lambda; **API-level warm** `p50 = 1.96 s`, `p95 = 2.66 s` across 30 calls after 3 warm-ups with `0` cold starts; earlier 21-call runs measured `1.88 s` / `2.79 s` `p50`; local `n=400 tight` benchmark median is `0.065 s`). The winning strategy varies by run (both reach the same median moves; soft score decides), and end-to-end latency is bounded by `repair_full_hint` (`~0.87 s` solver time), so `~2 s` end-to-end vs `~0.03 s` for `repair_lns` alone (a `repair_lns`-only fast path is future work).
  - **UI-level** pre-warmed rehearsal wall times (2 runs): Late RSVP action took **4.51 s** (run 1) and **3.40 s** (run 2) (`3.4–4.5 s`); Infeasible conflict action took **6.01 s** (run 1) and **5.93 s** (run 2) (`~6 s`).
  - On-demand compare job (`POST /jobs` with `compare=true`, `full_resolve_hint`, ran earlier): moves **199 guests** in **~10 s** (`10.264 s` solver time, `15.85 s` end-to-end).
- **Infeasible Case (`F38` & `F70` pinned + `must_separate`):** Live AWS `job-98d534a9e340` returns `INFEASIBLE` with a proven-minimal 3-constraint core (`F38` pinned to `T23`, `F70` pinned to `T31`, `must_separate >= 6.0 m`) and one-click relaxation buttons.

## Shot List & Narration (~2:45 total)

### 0:00 – 0:15 | Hook & Headline Result
- **Visual:** Title / Floor Plan empty state -> click **"Load 400-Guest Winter Wedding Demo"**.
- **Narration:** "A family is planning a 400-guest winter wedding: elders must sit away from door draughts, wheelchair users need accessible aisles, and late RSVPs keep arriving. Typical events take **~0.03 s** on Lambda (**1.96 s** API-level warm median; **0.065 s** local benchmark median), moving **3 guests** while full re-solve shuffles **200–383 guests**."

### 0:15 – 0:55 | Floor Plan + Late RSVP Diff & Comparison
- **Visual:** Hover/click tables on the SVG floor plan showing blue draught zones, orange heater zones, wheelchair aisle, and `♿` / `❄` badges. Click **"Trigger Demo Late RSVP"** (3.4–4.5 s live wall time). Highlight purple moved-table rings, **Diff View** (`Moved: 3 guests`), and **Compare Panel** (`repair_lns`: **3 guests in 1.2 s** solver time vs on-demand `full_resolve_hint` ran earlier: **199 guests in ~10 s**).
- **Narration:** "Sthira isolates the local neighbourhood around the new family, keeps 0 hard violations, and moves **3 guests** in **1.2 s** solver time instead of **199 guests** in the **~10 s** on-demand compare job."

### 0:55 – 1:30 | Infeasibility Explanation & Relaxation
- **Visual:** Click **"Trigger Demo Infeasible Conflict"**. Show the **Why No Valid Plan Exists** panel naming `F38` (`T23`), `F70` (`T31`), their distance, and the `6.0 m` separation rule, then click a suggested relaxation button to produce `v3`.
- **Narration:** "When a constraint makes seating impossible, Sthira shrinks the conflict core with CP-SAT assumptions, names the exact pinned tables and distance, and suggests single-constraint relaxations you can apply in one click."

### 1:30 – 2:10 | AWS Architecture in Action (Console Walkthrough, `ap-south-1`)
- **Visual (exact AWS Console pages to screenshot/record):**
  1. **Step Functions -> State machines -> `SthiraStateMachine-zSUsEOghNMXh` -> Executions -> Graph view:** Show `RunPortfolio` Map running **two branches** (`repair_lns` + `repair_full_hint`) for normal repairs, noting the third branch (`full_resolve_hint`) appears only for `compare=true` or static solves (`static` × 2), feeding `SelectBest`.
  2. **DynamoDB -> Tables -> `PlanVersionsTable` -> Explore items:** Show versioned plan pointers, `winningStrategy`, `guestsMoved`, `planS3Key`.
  3. **CloudWatch -> Log groups -> `/aws/lambda/sthira-stack-SolveFunction-73KUXBBTfyeF`:** Show structured JSON `solve_candidate` logs (`0.03 s` `repair_lns`) and `Init Duration` (`2.3–2.9 s`).
  4. **S3 -> `sthira-stack-artifactsbucket-wbv4pjuvzwke`:** Show large instance/plan JSONs stored in S3 (avoiding Step Functions 256 KB / DynamoDB 400 KB limits).

### 2:10 – 2:35 | Benchmarks & Honest Limitation
- **Visual:** Switch to the **Benchmarks** tab showing `pareto_quality_vs_moves.png`, `guests_moved_by_method.png`, `soft_score_drift.png`, and the `n=400 tight` table.
- **Narration:** "Across **600 events × 6 methods**, Sthira cuts moves by **>95% versus full re-solve** and beats `greedy_insertion` (fails **59%** of tight `n=400` events) and `local_swap` (fails **48%**). Honest limitation: over a 5-event tight chain, `repair_lns` soft-score gap drifts from **8.9% to 15.7%** versus **0.4%–2.8%** for `full_resolve_hint`—solved by periodic full re-optimisation (and at 800 guests, static solving takes 9–12 s just for the first feasible solution)."

### 2:35 – 2:45 | Outro
- **Visual:** GitHub repo (`HirthikBalaji/sthira`) + `SUBMISSION.md` pointer.
