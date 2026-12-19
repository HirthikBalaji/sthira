"""Unit tests for all 6 event types and seeded event sequence generator."""

from dataclasses import replace

from solver.events import (
    AddConstraintEvent,
    AddFamilyEvent,
    BlockTableEvent,
    ChangeZoneEvent,
    RemoveFamilyEvent,
    ResizeFamilyEvent,
    apply_event,
    event_from_dict,
    generate_event_sequence,
)
from solver.generator import generate_instance
from solver.model import Family, Member


def test_all_event_types_and_round_trip() -> None:
    inst = generate_instance(n_guests=60, seed=5)

    # 1. ADD_FAMILY
    new_fam = Family(
        id="F_NEW",
        side="bride",
        members=(Member(id="G_NEW_1"), Member(id="G_NEW_2")),
    )
    ev1 = AddFamilyEvent(family=new_fam)
    assert event_from_dict(ev1.to_dict()) == ev1
    inst1 = apply_event(inst, ev1)
    assert len(inst1.families) == len(inst.families) + 1

    # 2. REMOVE_FAMILY
    victim = inst.families[0].id
    ev2 = RemoveFamilyEvent(family_id=victim)
    assert event_from_dict(ev2.to_dict()) == ev2
    inst2 = apply_event(inst1, ev2)
    assert all(f.id != victim for f in inst2.families)

    # 3. RESIZE_FAMILY
    target = inst2.families[0]
    ev3 = ResizeFamilyEvent(
        family_id=target.id,
        new_members=target.members + (Member(id="G_ADD_1"),),
    )
    assert event_from_dict(ev3.to_dict()) == ev3
    inst3 = apply_event(inst2, ev3)
    resized = next(f for f in inst3.families if f.id == target.id)
    assert resized.guest_count == target.guest_count + 1

    # 4. ADD_CONSTRAINT (separate, together, fixed)
    fa, fb = inst3.families[0].id, inst3.families[1].id
    ev4a = AddConstraintEvent(constraint_type="separate", a=fa, b=fb, reason="test")
    ev4b = AddConstraintEvent(constraint_type="together", a=fa, b=fb)
    ev4c = AddConstraintEvent(constraint_type="fixed", a=fa, table_id=inst3.tables[0].id)
    for ev in (ev4a, ev4b, ev4c):
        assert event_from_dict(ev.to_dict()) == ev
    inst4 = apply_event(apply_event(apply_event(inst3, ev4a), ev4b), ev4c)
    assert any(p.a == fa and p.b == fb for p in inst4.constraints.must_separate)
    assert any(p.a == fa and p.b == fb for p in inst4.constraints.must_together)
    assert any(x.family == fa and x.table == inst3.tables[0].id for x in inst4.constraints.fixed)

    # 5. BLOCK_TABLE
    ev5 = BlockTableEvent(table_id=inst4.tables[-1].id)
    assert event_from_dict(ev5.to_dict()) == ev5
    inst5 = apply_event(inst4, ev5)
    assert inst5.table_map()[inst4.tables[-1].id].blocked is True

    # 6. CHANGE_ZONE
    heater_id = next(z.id for z in inst5.venue.zones if z.type == "heater")
    ev6 = ChangeZoneEvent(zone_id=heater_id, disabled=True)
    assert event_from_dict(ev6.to_dict()) == ev6
    inst6 = apply_event(inst5, ev6)
    assert all(z.id != heater_id for z in inst6.venue.zones)

    # Also test changing zone type
    draught_id = next(z.id for z in inst6.venue.zones if z.type == "draught")
    ev6b = ChangeZoneEvent(zone_id=draught_id, new_type="heater")
    inst6b = apply_event(inst6, ev6b)
    assert any(z.id == draught_id and z.type == "heater" for z in inst6b.venue.zones)
    _ = replace(inst6b)


def test_generate_event_sequence_with_infeasible_label() -> None:
    inst = generate_instance(n_guests=80, seed=11)
    seq1 = generate_event_sequence(inst, seed=99, n_events=5, include_infeasible=True)
    seq2 = generate_event_sequence(inst, seed=99, n_events=5, include_infeasible=True)
    assert [g.description for g in seq1] == [g.description for g in seq2]
    assert len(seq1) == 5
    assert all(g.generator_expected_feasible for g in seq1[:-1])
    assert seq1[-1].generator_expected_feasible is False
