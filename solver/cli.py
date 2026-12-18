"""Command-line interface for Sthira local generation and solving."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from solver.cpsat import SolverConfig, solve_static
from solver.generator import generate_instance
from solver.model import Instance


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sthira", description="Sthira wedding seating CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    gen_p = sub.add_parser("generate", help="Generate a synthetic wedding instance")
    gen_p.add_argument("--n-guests", type=int, default=400)
    gen_p.add_argument("--seed", type=int, default=42)
    gen_p.add_argument("--out", type=Path, required=True)

    solve_p = sub.add_parser("solve", help="Solve a wedding instance")
    solve_p.add_argument("--instance", type=Path, required=True)
    solve_p.add_argument("--out", type=Path, required=True)
    solve_p.add_argument("--time-limit", type=float, default=15.0)
    solve_p.add_argument("--workers", type=int, default=4)
    solve_p.add_argument("--seed", type=int, default=42)

    args = parser.parse_args(argv)

    if args.command == "generate":
        inst = generate_instance(n_guests=args.n_guests, seed=args.seed)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(inst.to_dict(), indent=2), encoding="utf-8")
        print(
            f"Generated synthetic instance: {args.n_guests} guests, "
            f"{len(inst.families)} families, {len(inst.tables)} tables -> {args.out}"
        )
        return 0

    if args.command == "solve":
        data = json.loads(args.instance.read_text(encoding="utf-8"))
        inst = Instance.from_dict(data)
        res = solve_static(
            inst,
            SolverConfig(
                time_limit_s=args.time_limit,
                num_workers=args.workers,
                random_seed=args.seed,
            ),
        )
        if res.plan is None:
            print(f"Solve failed: status={res.status} in {res.solve_time_s:.2f}s")
            return 1
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res.plan.to_dict(), indent=2), encoding="utf-8")
        print(
            f"Solved: status={res.status}, time={res.solve_time_s:.2f}s, "
            f"obj={res.objective_value}, violations={len(res.violations)} -> {args.out}"
        )
        return 0 if not res.violations else 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
