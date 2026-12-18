"""Property-based tests for synthetic generator and schema round-trip."""

import os

from hypothesis import given, settings
from hypothesis import strategies as st

from solver.generator import generate_instance
from solver.geometry import compute_venue_geometry
from solver.model import Instance

settings.register_profile("fast", max_examples=12, deadline=None)
settings.register_profile("thorough", max_examples=200, deadline=None)
settings.load_profile(os.getenv("HYPOTHESIS_PROFILE", "fast"))


@given(
    n_guests=st.integers(min_value=40, max_value=420),
    seed=st.integers(min_value=0, max_value=10_000),
)
def test_generator_invariants_and_reproducibility(n_guests: int, seed: int) -> None:
    inst1 = generate_instance(n_guests=n_guests, seed=seed)
    inst2 = generate_instance(n_guests=n_guests, seed=seed)

    assert inst1.to_dict() == inst2.to_dict()
    assert Instance.from_dict(inst1.to_dict()) == inst1

    total_guests = sum(f.guest_count for f in inst1.families)
    assert total_guests == n_guests

    total_capacity = sum(t.capacity for t in inst1.tables if not t.blocked)
    total_demand = sum(f.seat_demand for f in inst1.families)
    assert total_capacity > total_demand

    geo = compute_venue_geometry(inst1)
    safe_wc_tables = [
        t
        for t in inst1.tables
        if geo.tables[t.id].draught_score <= inst1.config.draught_threshold
        and geo.tables[t.id].wheelchair_reachable
    ]
    assert len(safe_wc_tables) >= 1

    for fam in inst1.families:
        assert fam.id.startswith("F")
        for member in fam.members:
            assert member.id.startswith("G")
