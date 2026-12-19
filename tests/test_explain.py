"""Tests for Phase 5 deterministic infeasibility explanations and relaxations."""

from dataclasses import replace

from solver.events import AddConstraintEvent, BlockTableEvent, apply_event
from solver.explain import explain_infeasibility
from solver.generator import generate_instance
from solver.model import Family, FixedConstraint, Member


def test_explain_conflicting_fixed_and_separate() -> None:
    inst = generate_instance(n_guests=40, seed=5)
    # Pin F1 and F2 to two adjacent safe tables (< 6m apart) and require must_separate
    t1, t2 = inst.tables[-2], inst.tables[-1]
    f1, f2 = inst.families[0], inst.families[1]
    inst_pinned = replace(
        inst,
        constraints=replace(
            inst.constraints,
            fixed=(
                FixedConstraint(family=f1.id, table=t1.id),
                FixedConstraint(family=f2.id, table=t2.id),
            ),
            must_separate=(),
            must_together=(),
        ),
    )
    inst_bad = apply_event(
        inst_pinned,
        AddConstraintEvent(
            constraint_type="separate",
            a=f1.id,
            b=f2.id,
            reason="family dispute",
        ),
    )
    exp = explain_infeasibility(inst_bad, shrink_budget_s=3.0)
    assert exp.infeasible is True
    assert len(exp.conflicts) >= 2
    conflict_types = {c.constraint_type for c in exp.conflicts}
    assert "H5_MUST_SEPARATE" in conflict_types
    assert "H7_FIXED" in conflict_types
    assert any(r.feasible_if_dropped for r in exp.relaxations)
    assert "Core proven minimal" in exp.summary or "NOT proven minimal" in exp.summary


def test_explain_blocked_pinned_table() -> None:
    inst = generate_instance(n_guests=80, seed=5)
    pinned = {x.family for x in inst.constraints.fixed}
    f1 = next(f for f in inst.families if f.id not in pinned and not f.has_wheelchair)
    t1 = inst.tables[-1]
    inst_pin = apply_event(
        inst, AddConstraintEvent(constraint_type="fixed", a=f1.id, table_id=t1.id)
    )
    inst_bad = apply_event(inst_pin, BlockTableEvent(table_id=t1.id))
    exp = explain_infeasibility(inst_bad, shrink_budget_s=3.0)
    assert exp.infeasible is True
    types = {c.constraint_type for c in exp.conflicts}
    assert "H7_FIXED" in types
    assert "H8_BLOCKED_TABLE" in types
    assert any(r.feasible_if_dropped for r in exp.relaxations)


def test_explain_oversized_family() -> None:
    inst = generate_instance(n_guests=40, seed=1)
    huge = Family(id="F_HUGE", side="bride", members=tuple(Member(f"GH{i}") for i in range(20)))
    inst_bad = replace(inst, families=inst.families + (huge,))
    exp = explain_infeasibility(inst_bad)
    assert exp.infeasible is True
    assert exp.proven_minimal is True
    assert exp.conflicts[0].constraint_type == "H2_CAPACITY_SINGLE_FAMILY"
    assert "F_HUGE" in exp.summary
