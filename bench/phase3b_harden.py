"""Phase 3b evidence hardening: normal vs tight profiles, paired analysis, fair latency."""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any, Literal

import numpy as np

from solver.baselines import (
    full_resolve_hint,
    greedy_insertion,
    local_swap,
    naive_full_resolve,
    repair_full_hint,
)
from solver.cpsat import SolverConfig, solve_static
from solver.events import apply_event, generate_event_sequence
from solver.generator import generate_instance
from solver.repair import RepairConfig, RepairResult, repair_lns


def _pct(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    return round(float(np.percentile(vals, q)), 3)


def _time_to_reach_obj(
    trace: tuple[tuple[float, float], ...],
    target_obj: float | None,
) -> float | None:
    if target_obj is None or not trace:
        return None
    for t_s, obj in trace:
        if obj >= target_obj - 1e-6:
            return round(t_s, 3)
    return None


def _run_profile(
    profile: Literal["normal", "tight"],
    n_instances: int,
    n_guests: int,
    n_events: int,
    time_limit_s: float,
    num_workers: int,
) -> dict[str, Any]:
    fill_ratio = 0.82 if profile == "normal" else 0.93
    methods: dict[str, Any] = {
        "repair_lns": repair_lns,
        "repair_full_hint": repair_full_hint,
        "naive_full_resolve": naive_full_resolve,
        "full_resolve_hint": full_resolve_hint,
        "greedy_insertion": greedy_insertion,
        "local_swap": local_swap,
    }

    records: dict[str, list[dict[str, Any]]] = {m: [] for m in methods}
    ref_scores: list[float] = []
    utilisations: list[float] = []
    zero_move_by_type: dict[str, list[int]] = {}
    local_swap_improved = 0
    local_swap_total = 0

    for seed in range(n_instances):
        inst = generate_instance(n_guests=n_guests, seed=seed, fill_ratio=fill_ratio)
        init = solve_static(
            inst,
            SolverConfig(time_limit_s=10.0, num_workers=4, random_seed=seed),
        )
        if init.plan is None:
            print(f"[{profile} seed={seed}] initial solve failed", flush=True)
            continue

        curr_inst = inst
        curr_plan = init.plan

        # Generate events step-by-step so tight profile can inspect live curr_plan
        for step_idx in range(n_events):
            ge = generate_event_sequence(
                curr_inst,
                seed=seed * 100 + step_idx + 500,
                n_events=1,
                profile=profile,
                prev_plan=curr_plan,
            )[0]
            next_inst = apply_event(curr_inst, ge.event)
            total_cap = sum(t.capacity for t in next_inst.tables if not t.blocked)
            total_dem = sum(f.seat_demand for f in next_inst.families)
            utilisations.append(total_dem / total_cap if total_cap > 0 else 0.0)

            cfg = RepairConfig(
                time_limit_s=time_limit_s,
                num_workers=num_workers,
                random_seed=seed * 100 + step_idx,
                record_trace=True,
            )

            step_res: dict[str, RepairResult] = {}
            for mname, mfn in methods.items():
                res = mfn(next_inst, curr_plan, cfg)
                step_res[mname] = res
                if mname == "local_swap" and res.plan is not None:
                    local_swap_total += 1
                    if res.plan.metadata.get("swaps_improved"):
                        local_swap_improved += 1

                records[mname].append(
                    {
                        "seed": seed,
                        "step": step_idx,
                        "event_kind": ge.event.kind,
                        "status": res.status,
                        "success": res.plan is not None and len(res.violations) == 0,
                        "returned_invalid": res.plan is not None and len(res.violations) > 0,
                        "guests_moved": res.guests_moved,
                        "weighted_moves": res.weighted_moves,
                        "soft_score": res.soft_score,
                        "solve_time_s": round(res.solve_time_s, 4),
                        "first_feasible_time_s": (
                            round(res.first_feasible_time_s, 4)
                            if res.first_feasible_time_s is not None
                            else None
                        ),
                        "trace": res.solution_trace,
                    }
                )

            lns_res = step_res["repair_lns"]
            if lns_res.plan is not None and lns_res.guests_moved is not None:
                zero_move_by_type.setdefault(ge.event.kind, []).append(
                    1 if lns_res.guests_moved == 0 else 0
                )

            ref_res = full_resolve_hint(
                next_inst,
                curr_plan,
                RepairConfig(time_limit_s=12.0, num_workers=4, random_seed=seed * 100 + step_idx),
            )
            ref_scores.append(
                ref_res.soft_score if ref_res.soft_score is not None else float("nan")
            )

            if lns_res.plan is not None:
                curr_plan = lns_res.plan
            elif step_res["full_resolve_hint"].plan is not None:
                curr_plan = step_res["full_resolve_hint"].plan
            curr_inst = next_inst

        print(f"[{profile}] Completed seed {seed + 1}/{n_instances}", flush=True)

    # Summarize methods
    method_summary: dict[str, Any] = {}
    lns_rows = records["repair_lns"]
    for mname, rows in records.items():
        succ = [r for r in rows if r["success"]]
        fails = len(rows) - len(succ)
        invalid_ret = sum(1 for r in rows if r["returned_invalid"])
        moves = [float(r["guests_moved"]) for r in succ if r["guests_moved"] is not None]
        times = [float(r["solve_time_s"]) for r in rows]
        ff_times = [
            float(r["first_feasible_time_s"])
            for r in succ
            if r["first_feasible_time_s"] is not None
        ]
        gap_pcts: list[float] = []
        for idx, r in enumerate(rows):
            if r["success"] and r["soft_score"] is not None and idx < len(ref_scores):
                ref_s = ref_scores[idx]
                if not np.isnan(ref_s) and abs(ref_s) > 1e-9:
                    gap_pcts.append((ref_s - float(r["soft_score"])) / abs(ref_s) * 100.0)

        m_rec: dict[str, Any] = {
            "total_events": len(rows),
            "successes": len(succ),
            "failures_or_timeouts": fails,
            "returned_invalid_plans": invalid_ret,
            "guests_moved_median": round(statistics.median(moves), 2) if moves else None,
            "guests_moved_p95": _pct(moves, 95),
            "soft_gap_pct_median": round(statistics.median(gap_pcts), 2) if gap_pcts else None,
            "latency_p50_s": _pct(times, 50),
            "latency_p95_s": _pct(times, 95),
            "first_feasible_p50_s": _pct(ff_times, 50),
            "first_feasible_p95_s": _pct(ff_times, 95),
        }

        if mname in ("naive_full_resolve", "full_resolve_hint"):
            reached_times: list[float] = []
            not_reached = 0
            for idx, r in enumerate(rows):
                lns_obj = lns_rows[idx]["soft_score"] if lns_rows[idx]["success"] else None
                t_reach = _time_to_reach_obj(r["trace"], lns_obj)
                if t_reach is not None:
                    reached_times.append(t_reach)
                else:
                    not_reached += 1
            m_rec["reached_lns_obj_count"] = len(reached_times)
            m_rec["not_reached_lns_obj_count"] = not_reached
            m_rec["time_to_lns_obj_p50_s"] = _pct(reached_times, 50)

        method_summary[mname] = m_rec

    # Paired analysis: repair_lns vs greedy_insertion and vs repair_full_hint
    paired: dict[str, Any] = {}
    for other in ("greedy_insertion", "repair_full_hint"):
        o_rows = records[other]
        move_diffs: list[float] = []
        soft_diffs: list[float] = []
        for r_lns, r_o in zip(lns_rows, o_rows, strict=True):
            if r_lns["success"] and r_o["success"]:
                if r_lns["guests_moved"] is not None and r_o["guests_moved"] is not None:
                    move_diffs.append(float(r_lns["guests_moved"] - r_o["guests_moved"]))
                if r_lns["soft_score"] is not None and r_o["soft_score"] is not None:
                    soft_diffs.append(float(r_lns["soft_score"] - r_o["soft_score"]))
        paired[f"repair_lns_minus_{other}"] = {
            "n_paired": len(soft_diffs),
            "moves_diff_median": round(statistics.median(move_diffs), 3) if move_diffs else None,
            "moves_diff_mean": round(statistics.mean(move_diffs), 3) if move_diffs else None,
            "soft_diff_median": round(statistics.median(soft_diffs), 3) if soft_diffs else None,
            "soft_diff_mean": round(statistics.mean(soft_diffs), 3) if soft_diffs else None,
            "lns_strictly_better_soft_count": sum(1 for d in soft_diffs if d > 1e-6),
            "lns_strictly_worse_soft_count": sum(1 for d in soft_diffs if d < -1e-6),
        }

    zero_frac = {
        k: {
            "count": len(v),
            "zero_move_fraction": round(sum(v) / len(v), 3) if v else None,
        }
        for k, v in sorted(zero_move_by_type.items())
    }

    return {
        "profile": profile,
        "fill_ratio": fill_ratio,
        "venue_utilisation_mean": round(statistics.mean(utilisations), 4) if utilisations else None,
        "venue_utilisation_min": round(min(utilisations), 4) if utilisations else None,
        "venue_utilisation_max": round(max(utilisations), 4) if utilisations else None,
        "zero_move_fraction_by_event_type": zero_frac,
        "local_swap_improved_count": local_swap_improved,
        "local_swap_total_succeeded": local_swap_total,
        "methods": method_summary,
        "paired_analysis": paired,
    }


def main() -> None:
    # Item 8: first-feasible time at n=400, num_workers=2 with complete hints
    ff_static: list[float] = []
    ff_repair: list[float] = []
    for s in range(5):
        inst = generate_instance(n_guests=400, seed=s)
        res = solve_static(inst, SolverConfig(time_limit_s=10.0, num_workers=2, random_seed=s))
        if res.first_feasible_time_s is not None:
            ff_static.append(res.first_feasible_time_s)
        if res.plan is not None:
            ge = generate_event_sequence(
                inst, seed=s + 10, n_events=1, profile="tight", prev_plan=res.plan
            )[0]
            next_inst = apply_event(inst, ge.event)
            r_res = repair_full_hint(
                next_inst, res.plan, RepairConfig(time_limit_s=9.0, num_workers=2, random_seed=s)
            )
            if r_res.first_feasible_time_s is not None:
                ff_repair.append(r_res.first_feasible_time_s)

    item8 = {
        "static_complete_hint_ff_times_s": [round(x, 3) for x in ff_static],
        "static_complete_hint_ff_med_s": (
            round(statistics.median(ff_static), 3) if ff_static else None
        ),
        "repair_full_hint_ff_times_s": [round(x, 3) for x in ff_repair],
        "repair_full_hint_ff_med_s": round(statistics.median(ff_repair), 3) if ff_repair else None,
    }
    print(f"[Item 8] {item8}", flush=True)

    normal_res = _run_profile(
        "normal", n_instances=10, n_guests=400, n_events=5, time_limit_s=9.0, num_workers=2
    )
    tight_res = _run_profile(
        "tight", n_instances=10, n_guests=400, n_events=5, time_limit_s=9.0, num_workers=2
    )

    out = {"item8_complete_hints": item8, "normal": normal_res, "tight": tight_res}
    out_path = Path("results/phase3b_harden.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Saved {out_path}", flush=True)


if __name__ == "__main__":
    main()
