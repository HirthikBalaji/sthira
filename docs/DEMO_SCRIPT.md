# Sthira — Demo Video Script (< 3:00)

## Repeatable Demo Data
- **Seed & Scenario:** `demo/scenario.json` (`seed = 42`, `n_guests = 400`, `tight` profile `fill_ratio = 0.93`, precomputed initial plan `v1`).
- **Late RSVP:** Family `F_DEMO_LATE` (6 guests, 1 cold-sensitive elder) -> `repair_lns` moves **3 guests in 1.035 s** vs `full_resolve_hint` moving **179 guests in 9.281 s**.
- **Infeasible Case:** Conflicting constraint button in Demo panel -> plain-language conflict core + one-click relaxation.

## Shot List & Narration

### 0:00 – 0:20 | Hook & Headline Result
- **Visual:** Title / Floor Plan empty state -> click **"Load 400-Guest Winter Wedding Demo"**.
- **Narration:** "A family is planning a 400-guest winter wedding: elders must sit away from door draughts, wheelchair users need accessible aisles, and late RSVPs keep arriving. Sthira repairs a tight 400-guest plan in **0.065 s** median moving **3 guests**, while full re-solve shuffles **200–383 guests**."

### 0:20 – 1:00 | Floor Plan + Late RSVP Diff & Comparison
- **Visual:** Hover/click tables on the SVG floor plan showing blue draught zones, orange heater zones, wheelchair aisle, and `♿` / `❄` badges. Click **"Trigger Demo Late RSVP"**. Highlight purple moved-table rings, **Diff View** (`Moved: 3 guests`), and **Compare Panel** (`repair_lns` vs `full_resolve_hint`).
- **Narration:** "Sthira isolates the local neighbourhood around the new family, keeps 0 hard violations, and moves only 3 guests instead of reshuffling 179."

### 1:00 – 1:40 | Infeasibility Explanation & Relaxation
- **Visual:** Click **"Trigger Demo Infeasible Conflict"**. Show the **Why No Valid Plan Exists** panel naming the conflicting constraints, then click a suggested relaxation button (`✓ restores feasibility`) to produce `v3`.
- **Narration:** "When a constraint makes seating impossible, Sthira shrinks the conflict core with CP-SAT assumptions and suggests single-constraint relaxations you can apply in one click."

### 1:40 – 2:20 | AWS Architecture in Action (Console Walkthrough)
- **Visual (exact AWS Console pages to screenshot/record):**
  1. **Step Functions -> State machines -> `SthiraStateMachine` -> Executions -> Graph view:** Show `RunPortfolio` Map branching to `repair_lns`, `repair_full_hint`, `full_resolve_hint` and `SelectBest`.
  2. **DynamoDB -> Tables -> `PlanVersionsTable` -> Explore items:** Show versioned plan pointers, `winningStrategy`, `guestsMoved`, `planS3Key`.
  3. **CloudWatch -> Log groups -> `/aws/lambda/SolveFunction`:** Show structured JSON `solve_candidate` logs with `job_id`, `cold_start`, `solve_time_s`.
  4. **S3 -> `ArtifactsBucket`:** Show large instance/plan JSONs stored in S3 (avoiding Step Functions 256 KB / DynamoDB 400 KB limits).

### 2:20 – 2:50 | Benchmarks & Honest Limitation
- **Visual:** Switch to the **Benchmarks** tab in the UI showing `pareto_quality_vs_moves.png`, `guests_moved_by_method.png`, and the `n=400 tight` table.
- **Narration:** "Across 3,600 benchmark runs, Sthira cuts moves by >95% and beats greedy/local-swap heuristics that fail 59% of tight events. Honest limitation: at 800 guests (~48k variables), static solving takes 9–12 s just for the first feasible solution."

### 2:50 – 3:00 | Outro
- **Visual:** GitHub repo (`HirthikBalaji/sthira`) + `SUBMISSION.md` pointer.
