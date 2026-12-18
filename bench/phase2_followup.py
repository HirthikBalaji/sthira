"""Phase 2 follow-up measurements: worker scaling, obj-vs-time trace, n=800, retries."""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt

from solver.cpsat import (
    SolverConfig,
    _build_greedy_hint,
    compute_allowed_tables,
    solve_static,
)
from solver.feasible_gen import generate_feasible
from solver.generator import generate_instance
from solver.geometry import compute_venue_geometry
from solver.validator import validate_plan


def main() -> None:
    scaling_path = Path("results/phase2_scaling.json")
    data: dict[str, Any] = json.loads(scaling_path.read_text(encoding="utf-8"))

    # A1 + A2: n=400, 10 seeds, num_workers in (1,2,4,8) at 8s and 30s
    worker_results: list[dict[str, Any]] = []
    traces: dict[int, list[tuple[float, float]]] = {}
    seeds_10 = list(range(10))

    for tl in (8.0, 30.0):
        for nw in (1, 2, 4, 8):
            ff_times: list[float] = []
            objs: list[float] = []
            statuses: dict[str, int] = {}
            viols = 0
            for s in seeds_10:
                inst = generate_instance(n_guests=400, seed=s)
                rec_trace = (tl == 30.0 and nw == 4 and s in (0, 1, 2))
                res = solve_static(
                    inst,
                    SolverConfig(
                        time_limit_s=tl,
                        num_workers=nw,
                        random_seed=s,
                        record_trace=rec_trace,
                    ),
                )
                statuses[res.status] = statuses.get(res.status, 0) + 1
                viols += len(res.violations)
                if res.first_feasible_time_s is not None:
                    ff_times.append(res.first_feasible_time_s)
                if res.objective_value is not None:
                    objs.append(res.objective_value)
                if rec_trace:
                    traces[s] = list(res.solution_trace)

            rec = {
                "time_limit_s": tl,
                "num_workers": nw,
                "statuses": statuses,
                "first_feasible_med_s": round(statistics.median(ff_times), 3) if ff_times else None,
                "first_feasible_max_s": round(max(ff_times), 3) if ff_times else None,
                "obj_med": round(statistics.median(objs), 2) if objs else None,
                "obj_min": round(min(objs), 2) if objs else None,
                "obj_max": round(max(objs), 2) if objs else None,
                "total_violations": viols,
            }
            worker_results.append(rec)
            print(f"[A1] {rec}", flush=True)

    # A2: Plot objective vs time for 3 seeds at n=400
    fig, ax = plt.subplots(figsize=(7, 4.2))
    for s, tr in traces.items():
        if tr:
            ts = [p[0] for p in tr]
            os_ = [p[1] for p in tr]
            ax.step(ts, os_, where="post", label=f"seed={s}")
    ax.set_xlabel("Wall-clock time (s)")
    ax.set_ylabel("Soft objective")
    ax.set_title("Sthira Static CP-SAT: Objective vs Time (n=400, 4 workers)")
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.tight_layout()
    plot_path = Path("results/phase2_obj_vs_time.png")
    fig.savefig(plot_path, dpi=150)
    plt.close(fig)
    print(f"[A2] Saved {plot_path}", flush=True)

    # A3: n=800 greedy hint check + 5 seeds at 60s
    n800_results: list[dict[str, Any]] = []
    for s in range(5):
        inst = generate_instance(n_guests=800, seed=s)
        geo = compute_venue_geometry(inst)
        allowed = compute_allowed_tables(inst, geo)
        hint = _build_greedy_hint(inst, geo, allowed)
        hint_clean = (hint is not None) and (len(validate_plan(inst, hint, geo)) == 0)

        res = solve_static(
            inst,
            SolverConfig(time_limit_s=60.0, num_workers=4, random_seed=s),
            geometry=geo,
            hint_plan=hint,
        )
        r8 = {
            "seed": s,
            "greedy_hint_clean": hint_clean,
            "status": res.status,
            "solve_time_s": round(res.solve_time_s, 3),
            "first_feasible_time_s": (
                round(res.first_feasible_time_s, 3)
                if res.first_feasible_time_s is not None
                else None
            ),
            "obj": round(res.objective_value, 2) if res.objective_value is not None else None,
            "violations": len(res.violations),
        }
        n800_results.append(r8)
        print(f"[A3] {r8}", flush=True)

    # A4: generate_feasible retry counts per size
    retry_summary: dict[str, list[int]] = {}
    for n, count in ((100, 10), (200, 10), (400, 10), (800, 5)):
        retries: list[int] = []
        tl_gen = 25.0 if n == 800 else 10.0
        for s in range(count):
            out = generate_feasible(
                seed=s,
                n_guests=n,
                solver_config=SolverConfig(time_limit_s=tl_gen, num_workers=4, random_seed=s),
            )
            retries.append(out.retries)
        retry_summary[str(n)] = retries
        print(f"[A4] n={n} retries={retries}", flush=True)

    data["followup"] = {
        "worker_scaling_n400": worker_results,
        "obj_vs_time_traces": {str(k): v for k, v in traces.items()},
        "n800_60s": n800_results,
        "generate_feasible_retries": retry_summary,
    }
    scaling_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Updated {scaling_path}", flush=True)


if __name__ == "__main__":
    main()
