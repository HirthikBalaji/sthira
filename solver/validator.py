"""Independent hard-constraint validator (no CP-SAT imports)."""

from __future__ import annotations

from dataclasses import dataclass

from solver.geometry import VenueGeometry, compute_venue_geometry
from solver.model import Instance, Plan


@dataclass(frozen=True)
class Violation:
    code: str
    message: str
    entities: tuple[str, ...] = ()


def validate_plan(
    instance: Instance,
    plan: Plan,
    geometry: VenueGeometry | None = None,
) -> list[Violation]:
    """Verify all hard constraints H1-H8 independently of the solver."""
    geo = geometry if geometry is not None else compute_venue_geometry(instance)
    violations: list[Violation] = []

    table_map = instance.table_map()
    family_map = instance.family_map()

    # H1: Every family seated at exactly one valid table; no unknown families
    for fam_id in plan.assignments:
        if fam_id not in family_map:
            violations.append(
                Violation(
                    code="H1_UNKNOWN_FAMILY",
                    message=f"Plan assigns unknown family {fam_id}",
                    entities=(fam_id,),
                )
            )

    table_loads: dict[str, int] = {t.id: 0 for t in instance.tables}
    table_occupants: dict[str, list[str]] = {t.id: [] for t in instance.tables}

    for fam in instance.families:
        tid = plan.assignments.get(fam.id)
        if tid is None:
            violations.append(
                Violation(
                    code="H1_UNASSIGNED",
                    message=f"Family {fam.id} is not assigned to any table",
                    entities=(fam.id,),
                )
            )
            continue
        if tid not in table_map:
            violations.append(
                Violation(
                    code="H1_UNKNOWN_TABLE",
                    message=f"Family {fam.id} assigned to unknown table {tid}",
                    entities=(fam.id, tid),
                )
            )
            continue

        table_loads[tid] += fam.seat_demand
        table_occupants[tid].append(fam.id)

        t_geo = geo.tables[tid]
        # H3: Cold-sensitive families require draught_score <= draught_threshold
        if fam.has_cold_sensitive and t_geo.draught_score > instance.config.draught_threshold:
            violations.append(
                Violation(
                    code="H3_DRAUGHT",
                    message=(
                        f"Cold-sensitive family {fam.id} seated at {tid} "
                        f"(draught={t_geo.draught_score:.3f} > {instance.config.draught_threshold})"
                    ),
                    entities=(fam.id, tid),
                )
            )

        # H4: Wheelchair families require reachable table
        if fam.has_wheelchair and not t_geo.wheelchair_reachable:
            violations.append(
                Violation(
                    code="H4_WHEELCHAIR",
                    message=f"Wheelchair family {fam.id} seated at unreachable table {tid}",
                    entities=(fam.id, tid),
                )
            )

    # H2: Table capacity (wheelchair = 2 seat-equivalents)
    for t in instance.tables:
        load = table_loads[t.id]
        if load > t.capacity:
            violations.append(
                Violation(
                    code="H2_CAPACITY",
                    message=f"Table {t.id} over capacity ({load} > {t.capacity})",
                    entities=(t.id,),
                )
            )
        # H8: Blocked tables hold nobody
        if t.blocked and table_occupants[t.id]:
            violations.append(
                Violation(
                    code="H8_BLOCKED_TABLE",
                    message=f"Blocked table {t.id} holds families {table_occupants[t.id]}",
                    entities=(t.id, *table_occupants[t.id]),
                )
            )

    # H5: Must-separate (not same table AND distance >= min_separation_m)
    for sep in instance.constraints.must_separate:
        ta = plan.assignments.get(sep.a)
        tb = plan.assignments.get(sep.b)
        if ta is None or tb is None or ta not in table_map or tb not in table_map:
            continue
        dist = geo.distances[(ta, tb)]
        if ta == tb or dist < instance.config.min_separation_m - 1e-9:
            violations.append(
                Violation(
                    code="H5_MUST_SEPARATE",
                    message=(
                        f"Families {sep.a} ({ta}) and {sep.b} ({tb}) must be >= "
                        f"{instance.config.min_separation_m}m apart, got {dist:.2f}m"
                    ),
                    entities=(sep.a, sep.b, ta, tb),
                )
            )

    # H6: Must-together (when hard)
    if instance.config.must_together_hard:
        for tog in instance.constraints.must_together:
            ta = plan.assignments.get(tog.a)
            tb = plan.assignments.get(tog.b)
            if ta is None or tb is None:
                continue
            if ta != tb:
                violations.append(
                    Violation(
                        code="H6_MUST_TOGETHER",
                        message=f"Families {tog.a} ({ta}) and {tog.b} ({tb}) must share a table",
                        entities=(tog.a, tog.b, ta, tb),
                    )
                )

    # H7: Fixed pins
    for fix in instance.constraints.fixed:
        ta = plan.assignments.get(fix.family)
        if ta is not None and ta != fix.table:
            violations.append(
                Violation(
                    code="H7_FIXED",
                    message=(
                        f"Fixed family {fix.family} expected at {fix.table}, got {ta}"
                    ),
                    entities=(fix.family, fix.table, ta),
                )
            )

    return violations
