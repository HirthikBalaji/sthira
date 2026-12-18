"""Full benchmark harness supporting shared_ref and per_chain sequential modes."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Literal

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
from solver.model import Plan
from solver.repair import RepairConfig, RepairResult, repair_lns


def _run_cell(
    n_guests: int,
    profile: Literal["normal", "tight"],
    n_chains: int,
    n_events: int,
    time_limit_s: float,
    ref_time_limit_s: float,
    num_workers: int,
    mode: Literal["shared_ref", "per_chain"],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    fill_ratio = 0.82 if profile == "normal" else 0.93
    methods: dict[str, Any] = {
        "repair_lns": repair_lns,
        "repair_full_hint": repair_full_hint,
        "full_resolve_hint": full_resolve_hint,
        "naive_full_resolve": naive_full_resolve,
        "greedy_insertion": greedy_insertion,
        "local_swap": local_swap,
    }
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []

    for seed in range(n_chains):
        inst = generate_instance(n_guests=n_guests, seed=seed, fill_ratio=fill_ratio)
        init = solve_static(
            inst,
            SolverConfig(time_limit_s=max(10.0, time_limit_s), num_workers=4, random_seed=seed),
        )
        if init.plan is None or init.violations:
            failures.append(
                {
                    "n_guests": n_guests,
                    "profile": profile,
                    "seed": seed,
                    "step": -1,
                    "method": "init",
                    "status": init.status,
                }
            )
            continue

        curr_inst = inst
        shared_plan = init.plan
        method_plans: dict[str, Plan] = {m: init.plan for m in methods}

        for step in range(n_events):
            ge = generate_event_sequence(
                curr_inst,
                seed=seed * 100 + step + 500,
                n_events=1,
                profile=profile,
                prev_plan=shared_plan,
            )[0]
            next_inst = apply_event(curr_inst, ge.event)

            ref_res = full_resolve_hint(
                next_inst,
                shared_plan,
                RepairConfig(
                    time_limit_s=ref_time_limit_s,
                    num_workers=4,
                    random_seed=seed * 100 + step,
                ),
            )
            ref_score = ref_res.soft_score

            cfg = RepairConfig(
                time_limit_s=time_limit_s,
                num_workers=num_workers,
                random_seed=seed * 100 + step,
            )
            step_plans: dict[str, RepairResult] = {}
            for mname, mfn in methods.items():
                prev_p = shared_plan if mode == "shared_ref" else method_plans[mname]
                res: RepairResult = mfn(next_inst, prev_p, cfg)
                step_plans[mname] = res
                ok = res.plan is not None and len(res.violations) == 0
                if mode == "per_chain" and ok and res.plan is not None:
                    method_plans[mname] = res.plan
                if not ok:
                    failures.append(
                        {
                            "n_guests": n_guests,
                            "profile": profile,
                            "seed": seed,
                            "step": step,
                            "event_kind": ge.event.kind,
                            "method": mname,
                            "status": res.status,
                        }
                    )
                rows.append(
                    {
                        "n_guests": n_guests,
                        "profile": profile,
                        "mode": mode,
                        "seed": seed,
                        "step": step,
                        "event_kind": ge.event.kind,
                        "method": mname,
                        "status": res.status,
                        "success": ok,
                        "returned_invalid": res.plan is not None and len(res.violations) > 0,
                        "guests_moved": res.guests_moved,
                        "weighted_moves": res.weighted_moves,
                        "soft_score": round(res.soft_score, 4)
                        if res.soft_score is not None
                        else None,
                        "ref_soft_score": round(ref_score, 4) if ref_score is not None else None,
                        "solve_time_s": round(res.solve_time_s, 4),
                        "first_feasible_time_s": (
                            round(res.first_feasible_time_s, 4)
                            if res.first_feasible_time_s is not None
                            else None
                        ),
                    }
                )

            if step_plans["repair_lns"].plan is not None:
                shared_plan = step_plans["repair_lns"].plan
            elif step_plans["full_resolve_hint"].plan is not None:
                shared_plan = step_plans["full_resolve_hint"].plan
            curr_inst = next_inst

        print(f"[bench n={n_guests} {profile}] seed {seed + 1}/{n_chains}", flush=True)

    return rows, failures


def _run_pareto_sweep(
    n_guests: int,
    n_seeds: int,
    lambdas: list[float],
    time_limit_s: float,
    num_workers: int,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for seed in range(n_seeds):
        inst = generate_instance(n_guests=n_guests, seed=seed, fill_ratio=0.93)
        init = solve_static(inst, SolverConfig(time_limit_s=10.0, num_workers=4, random_seed=seed))
        if init.plan is None:
            continue
        ge = generate_event_sequence(
            inst, seed=seed + 777, n_events=1, profile="tight", prev_plan=init.plan
        )[0]
        next_inst = apply_event(inst, ge.event)
        for lam in lambdas:
            res = repair_lns(
                next_inst,
                init.plan,
                RepairConfig(
                    time_limit_s=time_limit_s,
                    num_workers=num_workers,
                    random_seed=seed,
                    lambda_move=lam,
                ),
            )
            out.append(
                {
                    "seed": seed,
                    "lambda_move": lam,
                    "success": res.plan is not None and not res.violations,
                    "guests_moved": res.guests_moved,
                    "weighted_moves": res.weighted_moves,
                    "soft_score": round(res.soft_score, 4)
                    if res.soft_score is not None
                    else None,
                    "solve_time_s": round(res.solve_time_s, 4),
                }
            )
    return out


def run_benchmark(config: dict[str, Any], out_path: Path) -> dict[str, Any]:
    mode: Literal["shared_ref", "per_chain"] = config.get("mode", "shared_ref")
    all_rows: list[dict[str, Any]] = []
    all_failures: list[dict[str, Any]] = []

    for n in config["sizes"]:
        for prof in config["profiles"]:
            rows, fails = _run_cell(
                n_guests=int(n),
                profile=prof,
                n_chains=int(config["n_chains"]),
                n_events=int(config["n_events"]),
                time_limit_s=float(config["time_limit_s"]),
                ref_time_limit_s=float(config["ref_time_limit_s"]),
                num_workers=int(config["num_workers"]),
                mode=mode,
            )
            all_rows.extend(rows)
            all_failures.extend(fails)

    pareto_rows = _run_pareto_sweep(
        n_guests=int(config.get("pareto_n_guests", 400)),
        n_seeds=int(config.get("pareto_n_seeds", 5)),
        lambdas=[float(x) for x in config.get("pareto_lambdas", [0.0, 0.5, 2.0, 10.0])],
        time_limit_s=float(config["time_limit_s"]),
        num_workers=int(config["num_workers"]),
    )

    n800_rows: list[dict[str, Any]] = []
    n800_seeds = int(config.get("n800_seeds", 0))
    n800_tl = float(config.get("n800_time_limit_s", 60.0))
    for s in range(n800_seeds):
        inst = generate_instance(n_guests=800, seed=s)
        res = solve_static(inst, SolverConfig(time_limit_s=n800_tl, num_workers=4, random_seed=s))
        n800_rows.append(
            {
                "seed": s,
                "status": res.status,
                "solve_time_s": round(res.solve_time_s, 3),
                "first_feasible_time_s": (
                    round(res.first_feasible_time_s, 3)
                    if res.first_feasible_time_s is not None
                    else None
                ),
                "objective_value": (
                    round(res.objective_value, 2) if res.objective_value is not None else None
                ),
                "violations": len(res.violations),
            }
        )

    payload = {
        "config": config,
        "rows": all_rows,
        "failures": all_failures,
        "pareto": pareto_rows,
        "n800": n800_rows,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    csv_path = out_path.with_suffix(".csv")
    if all_rows:
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(all_rows[0].keys()))
            writer.writeheader()
            writer.writerows(all_rows)

    print(f"Saved {out_path} and {csv_path} ({len(all_rows)} rows)", flush=True)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Sthira benchmark suite")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    run_benchmark(cfg, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
