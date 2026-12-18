"""Phase 3 gate benchmark: 20 seeded instances (n=400) x 5 sequential events at num_workers=2."""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

import numpy as np

from solver.baselines import full_resolve, greedy_insertion, local_swap, repair_full_hint
from solver.cpsat import SolverConfig, solve_static
from solver.events import apply_event, generate_event_sequence
from solver.generator import generate_instance
from solver.repair import RepairConfig, RepairResult, repair_lns


def _pct(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    return round(float(np.percentile(vals, q)), 3)


def run_phase3_gate(
    n_instances: int = 20,
    n_guests: int = 400,
    n_events: int = 5,
    time_limit_s: float = 6.0,
    num_workers: int = 2,
    out_path: Path = Path("results/phase3_gate.json"),
) -> dict[str, Any]:
    methods: dict[str, Any] = {
        "repair_lns": repair_lns,
        "repair_full_hint": repair_full_hint,
        "full_resolve": full_resolve,
        "greedy_insertion": greedy_insertion,
        "local_swap": local_swap,
    }

    records: dict[str, list[dict[str, Any]]] = {m: [] for m in methods}
    ref_scores: list[float] = []

    for seed in range(n_instances):
        inst = generate_instance(n_guests=n_guests, seed=seed)
        init = solve_static(
            inst,
            SolverConfig(time_limit_s=10.0, num_workers=4, random_seed=seed),
        )
        if init.plan is None:
            print(f"[seed={seed}] initial solve failed: {init.status}", flush=True)
            continue

        seq = generate_event_sequence(inst, seed=seed + 500, n_events=n_events)
        curr_inst = inst
        # Each method evolves from the same previous plan at each step (paired comparison)
        curr_plan = init.plan

        for step_idx, ge in enumerate(seq):
            next_inst = apply_event(curr_inst, ge.event)
            cfg = RepairConfig(
                time_limit_s=time_limit_s,
                num_workers=num_workers,
                random_seed=seed * 100 + step_idx,
            )

            step_results: dict[str, RepairResult] = {}
            for mname, mfn in methods.items():
                res = mfn(next_inst, curr_plan, cfg)
                step_results[mname] = res
                records[mname].append(
                    {
                        "seed": seed,
                        "step": step_idx,
                        "event_kind": ge.event.kind,
                        "status": res.status,
                        "success": res.plan is not None and len(res.violations) == 0,
                        "violations": len(res.violations),
                        "guests_moved": res.guests_moved,
                        "weighted_moves": res.weighted_moves,
                        "soft_score": res.soft_score,
                        "solve_time_s": round(res.solve_time_s, 4),
                        "succeeded_k": res.succeeded_k,
                    }
                )

            # Long-run reference for soft score comparison (full_resolve at 15s, 4 workers)
            ref_res = full_resolve(
                next_inst,
                curr_plan,
                RepairConfig(time_limit_s=15.0, num_workers=4, random_seed=seed * 100 + step_idx),
            )
            if ref_res.soft_score is not None:
                ref_scores.append(ref_res.soft_score)
            else:
                ref_scores.append(float("nan"))

            # Advance shared state using repair_lns (or full_resolve if needed)
            if step_results["repair_lns"].plan is not None:
                curr_plan = step_results["repair_lns"].plan
            elif step_results["full_resolve"].plan is not None:
                curr_plan = step_results["full_resolve"].plan
            curr_inst = next_inst

        print(f"[Phase3] Completed seed {seed + 1}/{n_instances}", flush=True)

    summary: dict[str, Any] = {
        "config": {
            "n_instances": n_instances,
            "n_guests": n_guests,
            "n_events": n_events,
            "time_limit_s": time_limit_s,
            "num_workers": num_workers,
        },
        "methods": {},
    }

    for mname, rows in records.items():
        succ = [r for r in rows if r["success"]]
        fails = len(rows) - len(succ)
        viols = sum(r["violations"] for r in rows)
        moves = [float(r["guests_moved"]) for r in succ if r["guests_moved"] is not None]
        times = [float(r["solve_time_s"]) for r in rows]
        gaps: list[float] = []
        for idx, r in enumerate(rows):
            if r["success"] and r["soft_score"] is not None and idx < len(ref_scores):
                ref_s = ref_scores[idx]
                if not np.isnan(ref_s):
                    gaps.append(round(ref_s - float(r["soft_score"]), 2))

        m_summary = {
            "total_events": len(rows),
            "successes": len(succ),
            "failures_or_timeouts": fails,
            "total_violations": viols,
            "guests_moved_median": round(statistics.median(moves), 2) if moves else None,
            "guests_moved_p95": _pct(moves, 95),
            "soft_gap_vs_ref_median": round(statistics.median(gaps), 2) if gaps else None,
            "latency_p50_s": _pct(times, 50),
            "latency_p95_s": _pct(times, 95),
        }
        summary["methods"][mname] = m_summary
        print(f"[Summary] {mname}: {m_summary}", flush=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    run_phase3_gate()
