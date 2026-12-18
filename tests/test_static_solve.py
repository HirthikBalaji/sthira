"""Tests for the Phase 2 CP-SAT static seating solver and feasible generator."""

from dataclasses import replace

from solver.cpsat import SolverConfig, solve_static
from solver.feasible_gen import generate_feasible
from solver.generator import generate_instance
from solver.validator import validate_plan


def test_solve_400_guests_under_30s_and_validator_clean() -> None:
    inst = generate_instance(n_guests=400, seed=42)
    res = solve_static(inst, SolverConfig(time_limit_s=10.0, num_workers=4, random_seed=42))
    assert res.status in ("OPTIMAL", "FEASIBLE")
    assert res.plan is not None
    assert res.violations == ()
    assert validate_plan(inst, res.plan) == []
    assert res.solve_time_s <= 30.0
    assert res.model_num_vars > 0
    assert res.model_num_constraints > 0


def test_generate_feasible_returns_validator_clean_plans() -> None:
    for seed in (1, 2, 3):
        out = generate_feasible(
            seed=seed,
            n_guests=100,
            solver_config=SolverConfig(time_limit_s=5.0, num_workers=2, random_seed=seed),
        )
        assert out.solve_result.plan is not None
        assert out.solve_result.violations == ()
        assert validate_plan(out.instance, out.solve_result.plan) == []


def test_solve_small_instance_respects_soft_options() -> None:
    inst = generate_instance(n_guests=60, seed=7)
    inst_soft = replace(
        inst,
        config=replace(inst.config, must_together_hard=False, side_mixing_weight=2.0),
    )
    res = solve_static(inst_soft, SolverConfig(time_limit_s=5.0, num_workers=2, random_seed=7))
    assert res.status in ("OPTIMAL", "FEASIBLE")
    assert res.plan is not None
    assert res.violations == ()


def test_solve_infeasible_when_all_tables_blocked() -> None:
    inst = generate_instance(n_guests=40, seed=1)
    blocked_tables = tuple(replace(t, blocked=True) for t in inst.tables)
    infeasible_inst = replace(inst, tables=blocked_tables)
    res = solve_static(infeasible_inst, SolverConfig(time_limit_s=5.0))
    assert res.status == "INFEASIBLE"
    assert res.plan is None
