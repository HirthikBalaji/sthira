"""Phase 2 scaling measurement script: 10 seeds x (100, 200, 400, 800) guests."""

from __future__ import annotations

import json
import os
import statistics
from pathlib import Path
from typing import Any

from solver.cpsat import SolverConfig, solve_static
from solver.generator import generate_instance


def run_phase2_measure(
    sizes: tuple[int, ...] = (100, 200, 400, 800),
    seeds: tuple[int, ...] = tuple(range(10)),
    time_limit_s: float = 5.0,
    num_workers: int = 4,
    out_path: Path = Path("results/phase2_scaling.json"),
) -> dict[str, Any]:
    cpu_count = os.cpu_count() or 1
    summary: dict[str, Any] = {
        "cpu_count": cpu_count,
        "num_workers": num_workers,
        "time_limit_s": time_limit_s,
        "sizes": {},
    }

    print(
        f"Machine CPU cores: {cpu_count}, num_workers: {num_workers}, "
        f"time_limit_s: {time_limit_s}"
    )
    for n in sizes:
        times: list[float] = []
        objs: list[float] = []
        bounds: list[float] = []
        vars_list: list[int] = []
        cons_list: list[int] = []
        statuses: dict[str, int] = {}
        total_violations = 0

        for s in seeds:
            inst = generate_instance(n_guests=n, seed=s)
            res = solve_static(
                inst,
                SolverConfig(time_limit_s=time_limit_s, num_workers=num_workers, random_seed=s),
            )
            times.append(res.solve_time_s)
            statuses[res.status] = statuses.get(res.status, 0) + 1
            total_violations += len(res.violations)
            vars_list.append(res.model_num_vars)
            cons_list.append(res.model_num_constraints)
            if res.objective_value is not None:
                objs.append(res.objective_value)
            if res.best_bound is not None:
                bounds.append(res.best_bound)

        size_rec = {
            "n_guests": n,
            "n_seeds": len(seeds),
            "time_min_s": round(min(times), 3),
            "time_median_s": round(statistics.median(times), 3),
            "time_max_s": round(max(times), 3),
            "statuses": statuses,
            "obj_median": round(statistics.median(objs), 2) if objs else None,
            "bound_median": round(statistics.median(bounds), 2) if bounds else None,
            "vars_median": int(statistics.median(vars_list)),
            "cons_median": int(statistics.median(cons_list)),
            "total_violations": total_violations,
        }
        summary["sizes"][str(n)] = size_rec
        print(
            f"n={n}: time(min/med/max)={size_rec['time_min_s']}/{size_rec['time_median_s']}/"
            f"{size_rec['time_max_s']}s, statuses={statuses}, "
            f"obj_med={size_rec['obj_median']}, bound_med={size_rec['bound_median']}, "
            f"vars_med={size_rec['vars_median']}, cons_med={size_rec['cons_median']}, "
            f"viol={total_violations}"
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    run_phase2_measure()
