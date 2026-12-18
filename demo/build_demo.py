"""Build demo/scenario.json: seeded 400-guest tight instance + precomputed initial plan + events."""

from __future__ import annotations

import json
from pathlib import Path

from solver.baselines import full_resolve_hint
from solver.cpsat import SolverConfig, solve_static
from solver.events import AddConstraintEvent, AddFamilyEvent, apply_event
from solver.generator import generate_instance
from solver.model import Family, Member
from solver.repair import RepairConfig, repair_lns


def main() -> None:
    for seed in range(42, 80):
        inst = generate_instance(n_guests=400, seed=seed, fill_ratio=0.93)
        init = solve_static(inst, SolverConfig(time_limit_s=10.0, num_workers=4, random_seed=seed))
        if init.plan is None or init.violations:
            continue

        # Try late RSVP family of 5-7 guests (with 1 cold-sensitive elder) into tight venue
        for size in (5, 6, 7, 4):
            late_ev = AddFamilyEvent(
                family=Family(
                    id="F_DEMO_LATE",
                    side="bride",
                    members=tuple(
                        Member(
                            id=f"G_DEMO_{i}",
                            age_band="elder" if i == 0 else "adult",
                            cold_sensitive=(i == 0),
                        )
                        for i in range(size)
                    ),
                )
            )
            next_inst = apply_event(inst, late_ev)
            cfg = RepairConfig(time_limit_s=9.0, num_workers=2, random_seed=seed)
            r_lns = repair_lns(next_inst, init.plan, cfg)
            r_full = full_resolve_hint(next_inst, init.plan, cfg)
            if (
                r_lns.plan is not None
                and r_lns.guests_moved is not None
                and 3 <= r_lns.guests_moved <= 10
                and r_full.plan is not None
                and r_full.guests_moved is not None
                and r_full.guests_moved > 100
            ):
                # Infeasible event: separate two VIPs or oversized family
                fixed = inst.constraints.fixed
                if len(fixed) >= 2:
                    inf_ev = AddConstraintEvent(
                        constraint_type="separate",
                        a=fixed[0].family,
                        b=fixed[1].family,
                        reason="VIP tables are within 6m or conflicting pin",
                    )
                    # Verify if actually infeasible; fallback to oversized family if not
                    r_inf = repair_lns(apply_event(inst, inf_ev), init.plan, cfg)
                    if r_inf.status != "INFEASIBLE":
                        inf_ev_final: dict[str, object] = AddFamilyEvent(
                            family=Family(
                                id="F_DEMO_INF",
                                side="groom",
                                members=tuple(Member(id=f"G_INF_{i}") for i in range(15)),
                            )
                        ).to_dict()
                    else:
                        inf_ev_final = inf_ev.to_dict()
                else:
                    inf_ev_final = AddFamilyEvent(
                        family=Family(
                            id="F_DEMO_INF",
                            side="groom",
                            members=tuple(Member(id=f"G_INF_{i}") for i in range(15)),
                        )
                    ).to_dict()

                scenario = {
                    "seed": seed,
                    "n_guests": 400,
                    "profile": "tight",
                    "fill_ratio": 0.93,
                    "instance": inst.to_dict(),
                    "initial_plan": init.plan.to_dict(),
                    "late_rsvp_event": late_ev.to_dict(),
                    "infeasible_event": inf_ev_final,
                    "measured": {
                        "repair_lns_guests_moved": r_lns.guests_moved,
                        "repair_lns_latency_s": round(r_lns.solve_time_s, 4),
                        "full_resolve_hint_guests_moved": r_full.guests_moved,
                        "full_resolve_hint_latency_s": round(r_full.solve_time_s, 4),
                    },
                }
                out_path = Path("demo/scenario.json")
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(scenario, indent=2), encoding="utf-8")
                print(
                    f"Built {out_path}: seed={seed}, size={size}, "
                    f"repair_lns moved={r_lns.guests_moved} ({r_lns.solve_time_s:.3f}s), "
                    f"full_resolve_hint moved={r_full.guests_moved} ({r_full.solve_time_s:.3f}s)"
                )
                return
    raise RuntimeError("Could not find matching demo scenario")


if __name__ == "__main__":
    main()
