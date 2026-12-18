"""Tests for Phase 3 repair, LNS, baselines, and validator cleanliness."""

from hypothesis import given, settings
from hypothesis import strategies as st

from solver.baselines import full_resolve, greedy_insertion, local_swap
from solver.cpsat import SolverConfig, solve_static
from solver.events import AddFamilyEvent, RemoveFamilyEvent, apply_event, generate_event_sequence
from solver.generator import generate_instance
from solver.model import Family, Member
from solver.repair import RepairConfig, repair_full, repair_lns
from solver.validator import validate_plan


@settings(max_examples=8, deadline=None)
@given(seed=st.integers(min_value=0, max_value=500))
def test_repair_is_always_validator_clean(seed: int) -> None:
    inst = generate_instance(n_guests=60, seed=seed)
    init = solve_static(inst, SolverConfig(time_limit_s=5.0, num_workers=2, random_seed=seed))
    assert init.plan is not None
    events = generate_event_sequence(inst, seed=seed + 1, n_events=2, include_infeasible=False)
    curr_inst = inst
    curr_plan = init.plan
    for ge in events:
        next_inst = apply_event(curr_inst, ge.event)
        res = repair_lns(
            next_inst,
            curr_plan,
            RepairConfig(time_limit_s=5.0, num_workers=2, random_seed=seed),
        )
        if res.plan is not None:
            assert res.violations == ()
            assert validate_plan(next_inst, res.plan) == []
            curr_plan = res.plan
        curr_inst = next_inst


def test_lns_and_full_repair_agree_on_feasibility_and_infeasibility() -> None:
    inst = generate_instance(n_guests=60, seed=3)
    init = solve_static(inst, SolverConfig(time_limit_s=5.0, num_workers=2, random_seed=3))
    assert init.plan is not None

    # Feasible late RSVP (new family costs 0 moves)
    new_fam = Family(id="F_LATE", side="groom", members=(Member(id="G_L1"), Member(id="G_L2")))
    inst_ok = apply_event(inst, AddFamilyEvent(family=new_fam))
    r_lns = repair_lns(inst_ok, init.plan, RepairConfig(time_limit_s=5.0, num_workers=2))
    r_full = repair_full(inst_ok, init.plan, RepairConfig(time_limit_s=5.0, num_workers=2))
    assert r_lns.status in ("OPTIMAL", "FEASIBLE")
    assert r_full.status in ("OPTIMAL", "FEASIBLE")
    assert r_lns.plan is not None and validate_plan(inst_ok, r_lns.plan) == []
    assert r_full.plan is not None and validate_plan(inst_ok, r_full.plan) == []

    # Infeasible oversized family -> both must return INFEASIBLE explicitly with plan=None
    huge_fam = Family(
        id="F_HUGE",
        side="bride",
        members=tuple(Member(id=f"GH{i}") for i in range(25)),
    )
    inst_bad = apply_event(inst, AddFamilyEvent(family=huge_fam))
    b_lns = repair_lns(inst_bad, init.plan, RepairConfig(time_limit_s=5.0, num_workers=2))
    b_full = repair_full(inst_bad, init.plan, RepairConfig(time_limit_s=5.0, num_workers=2))
    assert b_lns.status == "INFEASIBLE" and b_lns.plan is None
    assert b_full.status == "INFEASIBLE" and b_full.plan is None


def test_baselines_and_weighted_pareto_mode() -> None:
    inst = generate_instance(n_guests=80, seed=9)
    init = solve_static(inst, SolverConfig(time_limit_s=5.0, num_workers=2, random_seed=9))
    assert init.plan is not None

    # Dropout frees seats -> 0 moves
    inst_drop = apply_event(inst, RemoveFamilyEvent(family_id=inst.families[-1].id))
    r_weighted = repair_lns(
        inst_drop,
        init.plan,
        RepairConfig(time_limit_s=4.0, num_workers=2, lambda_move=2.0),
    )
    assert r_weighted.plan is not None
    assert validate_plan(inst_drop, r_weighted.plan) == []

    # Late RSVP tested across all baselines
    inst_add = apply_event(
        inst,
        AddFamilyEvent(
            family=Family(id="F_ADD", side="bride", members=(Member("GA1"), Member("GA2")))
        ),
    )
    cfg = RepairConfig(time_limit_s=4.0, num_workers=2, random_seed=9)
    for fn in (greedy_insertion, local_swap, full_resolve):
        out = fn(inst_add, init.plan, cfg)
        assert out.plan is not None
        assert validate_plan(inst_add, out.plan) == []
