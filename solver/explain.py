"""Deterministic assumption-based infeasibility explanation and relaxation suggestions."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import Any

from ortools.sat.python import cp_model

from solver.cpsat import SolverConfig, solve_static
from solver.geometry import VenueGeometry, compute_venue_geometry
from solver.model import Constraints, Instance


@dataclass(frozen=True)
class ConflictItem:
    constraint_type: str
    entities: tuple[str, ...]
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "constraint_type": self.constraint_type,
            "entities": list(self.entities),
            "message": self.message,
        }


@dataclass(frozen=True)
class RelaxationSuggestion:
    constraint_type: str
    entities: tuple[str, ...]
    description: str
    feasible_if_dropped: bool
    relax_action: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "constraint_type": self.constraint_type,
            "entities": list(self.entities),
            "description": self.description,
            "feasible_if_dropped": self.feasible_if_dropped,
            "relax_action": self.relax_action,
        }


@dataclass(frozen=True)
class Explanation:
    infeasible: bool
    proven_minimal: bool
    summary: str
    conflicts: tuple[ConflictItem, ...]
    relaxations: tuple[RelaxationSuggestion, ...]
    elapsed_s: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "infeasible": self.infeasible,
            "proven_minimal": self.proven_minimal,
            "summary": self.summary,
            "conflicts": [c.to_dict() for c in self.conflicts],
            "relaxations": [r.to_dict() for r in self.relaxations],
            "elapsed_s": round(self.elapsed_s, 4),
        }


@dataclass(frozen=True)
class _AssumptionSpec:
    kind: str
    entities: tuple[str, ...]
    message: str
    relax_action: dict[str, Any] | None


def _drop_constraint(instance: Instance, spec: _AssumptionSpec) -> Instance | None:
    """Return a copy of instance with the single constraint represented by spec relaxed."""
    c = instance.constraints
    if spec.kind == "H5_MUST_SEPARATE":
        a, b = spec.entities
        return replace(
            instance,
            constraints=replace(
                c,
                must_separate=tuple(
                    p
                    for p in c.must_separate
                    if not ((p.a == a and p.b == b) or (p.a == b and p.b == a))
                ),
            ),
        )
    if spec.kind == "H6_MUST_TOGETHER":
        a, b = spec.entities
        return replace(
            instance,
            constraints=replace(
                c,
                must_together=tuple(
                    p
                    for p in c.must_together
                    if not ((p.a == a and p.b == b) or (p.a == b and p.b == a))
                ),
            ),
        )
    if spec.kind == "H7_FIXED":
        fid = spec.entities[0]
        return replace(
            instance,
            constraints=replace(c, fixed=tuple(x for x in c.fixed if x.family != fid)),
        )
    if spec.kind == "H8_BLOCKED_TABLE":
        tid = spec.entities[0]
        return replace(
            instance,
            tables=tuple(replace(t, blocked=False) if t.id == tid else t for t in instance.tables),
        )
    if spec.kind == "H3_DRAUGHT":
        fid = spec.entities[0]
        new_fams = []
        for f in instance.families:
            if f.id == fid:
                new_fams.append(
                    replace(
                        f,
                        members=tuple(replace(m, cold_sensitive=False) for m in f.members),
                    )
                )
            else:
                new_fams.append(f)
        return replace(instance, families=tuple(new_fams))
    if spec.kind == "H4_WHEELCHAIR":
        fid = spec.entities[0]
        new_fams = []
        for f in instance.families:
            if f.id == fid:
                new_fams.append(
                    replace(
                        f,
                        members=tuple(replace(m, wheelchair=False) for m in f.members),
                    )
                )
            else:
                new_fams.append(f)
        return replace(instance, families=tuple(new_fams))
    if spec.kind == "H2_CAPACITY":
        tid = spec.entities[0]
        return replace(
            instance,
            tables=tuple(
                replace(t, capacity=t.capacity + 4) if t.id == tid else t for t in instance.tables
            ),
        )
    return None


def explain_infeasibility(
    instance: Instance,
    geometry: VenueGeometry | None = None,
    shrink_budget_s: float = 3.0,
) -> Explanation:
    """Find a (near-)minimal conflicting core of hard constraints and relaxation suggestions."""
    t0 = time.perf_counter()
    geo = geometry if geometry is not None else compute_venue_geometry(instance)

    # Check single-family capacity impossibility first
    max_cap = max((t.capacity for t in instance.tables), default=0)
    oversized = [f for f in instance.families if f.seat_demand > max_cap]
    if oversized:
        conflicts = tuple(
            ConflictItem(
                constraint_type="H2_CAPACITY_SINGLE_FAMILY",
                entities=(f.id,),
                message=(
                    f"Family {f.id} requires {f.seat_demand} seat-equivalents, "
                    f"exceeding the largest table capacity ({max_cap} seats)."
                ),
            )
            for f in oversized
        )
        relaxations = tuple(
            RelaxationSuggestion(
                constraint_type="H2_CAPACITY_SINGLE_FAMILY",
                entities=(f.id,),
                description=f"Split or reduce family {f.id} to <= {max_cap} seats",
                feasible_if_dropped=True,
                relax_action={"action": "RESIZE_OR_SPLIT_FAMILY", "family_id": f.id},
            )
            for f in oversized
        )
        return Explanation(
            infeasible=True,
            proven_minimal=True,
            summary=(
                f"Infeasible: {conflicts[0].message} "
                "(Core proven minimal.)"
            ),
            conflicts=conflicts,
            relaxations=relaxations,
            elapsed_s=time.perf_counter() - t0,
        )

    model = cp_model.CpModel()
    x: dict[tuple[str, str], cp_model.IntVar] = {}
    for fam in instance.families:
        for t in instance.tables:
            x[(fam.id, t.id)] = model.new_bool_var(f"x_{fam.id}_{t.id}")
        # H1: Always-on assignment
        model.add_exactly_one(x[(fam.id, t.id)] for t in instance.tables)

    assump_vars: list[cp_model.IntVar] = []
    specs: list[_AssumptionSpec] = []

    def add_assump(spec: _AssumptionSpec) -> cp_model.IntVar:
        v = model.new_bool_var(f"a_{len(assump_vars)}_{spec.kind}")
        assump_vars.append(v)
        specs.append(spec)
        return v

    # H2: Capacity per table
    for t in instance.tables:
        a_cap = add_assump(
            _AssumptionSpec(
                kind="H2_CAPACITY",
                entities=(t.id,),
                message=f"Table {t.id} has capacity {t.capacity} seats.",
                relax_action={"action": "INCREASE_CAPACITY", "table_id": t.id, "delta": 4},
            )
        )
        load_e = sum(fam.seat_demand * x[(fam.id, t.id)] for fam in instance.families)
        model.add(load_e <= t.capacity).only_enforce_if(a_cap)

    # H8: Blocked tables
    for t in instance.tables:
        if t.blocked:
            a_blk = add_assump(
                _AssumptionSpec(
                    kind="H8_BLOCKED_TABLE",
                    entities=(t.id,),
                    message=f"Table {t.id} is marked blocked/unavailable.",
                    relax_action={"action": "UNBLOCK_TABLE", "table_id": t.id},
                )
            )
            model.add(sum(x[(fam.id, t.id)] for fam in instance.families) == 0).only_enforce_if(
                a_blk
            )

    # H3: Cold-sensitive families
    draught_tables = [
        t.id
        for t in instance.tables
        if geo.tables[t.id].draught_score > instance.config.draught_threshold
    ]
    for fam in instance.families:
        if fam.has_cold_sensitive and draught_tables:
            a_cold = add_assump(
                _AssumptionSpec(
                    kind="H3_DRAUGHT",
                    entities=(fam.id,),
                    message=(
                        f"Cold-sensitive family {fam.id} cannot sit at draughty tables "
                        f"({', '.join(draught_tables[:4])}"
                        f"{'...' if len(draught_tables) > 4 else ''})."
                    ),
                    relax_action={"action": "WAIVE_COLD_RULE", "family_id": fam.id},
                )
            )
            for tid in draught_tables:
                model.add(x[(fam.id, tid)] == 0).only_enforce_if(a_cold)

    # H4: Wheelchair accessibility
    unreach_tables = [t.id for t in instance.tables if not geo.tables[t.id].wheelchair_reachable]
    for fam in instance.families:
        if fam.has_wheelchair and unreach_tables:
            a_wc = add_assump(
                _AssumptionSpec(
                    kind="H4_WHEELCHAIR",
                    entities=(fam.id,),
                    message=(
                        f"Wheelchair family {fam.id} requires an accessible table "
                        f"(blocked from {len(unreach_tables)} unreachable tables)."
                    ),
                    relax_action={"action": "WAIVE_WHEELCHAIR_RULE", "family_id": fam.id},
                )
            )
            for tid in unreach_tables:
                model.add(x[(fam.id, tid)] == 0).only_enforce_if(a_wc)

    # H5: Must-separate
    min_sep = instance.config.min_separation_m - 1e-9
    fixed_map = {fix.family: fix.table for fix in instance.constraints.fixed}
    for sep in instance.constraints.must_separate:
        reason_str = f" ({sep.reason})" if sep.reason else ""
        ta = fixed_map.get(sep.a)
        tb = fixed_map.get(sep.b)
        if ta and tb and (ta, tb) in geo.distances:
            dist = geo.distances[(ta, tb)]
            msg = (
                f"Families {sep.a} (pinned to {ta}) and {sep.b} (pinned to {tb}) "
                f"are {dist:.1f} m apart, violating the "
                f"{instance.config.min_separation_m:.1f} m separation rule{reason_str}."
            )
        else:
            msg = (
                f"Families {sep.a} and {sep.b} must sit >= "
                f"{instance.config.min_separation_m} m apart{reason_str}."
            )
        a_sep = add_assump(
            _AssumptionSpec(
                kind="H5_MUST_SEPARATE",
                entities=(sep.a, sep.b),
                message=msg,
                relax_action={"action": "DROP_SEPARATE", "a": sep.a, "b": sep.b},
            )
        )
        for t1 in instance.tables:
            for t2 in instance.tables:
                if t1.id == t2.id or geo.distances[(t1.id, t2.id)] < min_sep:
                    model.add(x[(sep.a, t1.id)] + x[(sep.b, t2.id)] <= 1).only_enforce_if(a_sep)

    # H6: Must-together
    if instance.config.must_together_hard:
        for tog in instance.constraints.must_together:
            a_tog = add_assump(
                _AssumptionSpec(
                    kind="H6_MUST_TOGETHER",
                    entities=(tog.a, tog.b),
                    message=f"Families {tog.a} and {tog.b} must sit at the same table.",
                    relax_action={"action": "DROP_TOGETHER", "a": tog.a, "b": tog.b},
                )
            )
            for t in instance.tables:
                model.add(x[(tog.a, t.id)] == x[(tog.b, t.id)]).only_enforce_if(a_tog)

    # H7: Fixed pins
    for fix in instance.constraints.fixed:
        a_fix = add_assump(
            _AssumptionSpec(
                kind="H7_FIXED",
                entities=(fix.family, fix.table),
                message=f"Family {fix.family} is pinned to table {fix.table}.",
                relax_action={"action": "UNPIN_FAMILY", "family_id": fix.family},
            )
        )
        model.add(x[(fix.family, fix.table)] == 1).only_enforce_if(a_fix)

    # Initial check with all assumptions
    model.add_assumptions(assump_vars)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 3.0
    solver.parameters.num_workers = 1
    status = solver.solve(model)

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Explanation(
            infeasible=False,
            proven_minimal=True,
            summary="Instance is feasible; no conflict core exists.",
            conflicts=(),
            relaxations=(),
            elapsed_s=time.perf_counter() - t0,
        )

    if status != cp_model.INFEASIBLE:
        return Explanation(
            infeasible=True,
            proven_minimal=False,
            summary=(
                "Solver timed out before proving infeasibility; core is not proven minimal."
            ),
            conflicts=(),
            relaxations=(),
            elapsed_s=time.perf_counter() - t0,
        )

    # Extract sufficient assumptions -> map literal indices back to assumption indices
    lit_to_idx = {v.index: i for i, v in enumerate(assump_vars)}
    raw_core = solver.sufficient_assumptions_for_infeasibility()
    core: list[int] = [lit_to_idx[lit] for lit in raw_core if lit in lit_to_idx]
    if not core:
        core = list(range(len(assump_vars)))

    # Deletion filter within shrink_budget_s
    shrink_deadline = time.perf_counter() + shrink_budget_s
    proven_minimal = True
    for candidate in list(core):
        if time.perf_counter() >= shrink_deadline:
            proven_minimal = False
            break
        trial = [i for i in core if i != candidate]
        model.clear_assumptions()
        model.add_assumptions([assump_vars[i] for i in trial])
        s_trial = cp_model.CpSolver()
        s_trial.parameters.max_time_in_seconds = 0.5
        s_trial.parameters.num_workers = 1
        if s_trial.solve(model) == cp_model.INFEASIBLE:
            core = trial

    conflicts = tuple(
        ConflictItem(
            constraint_type=specs[i].kind,
            entities=specs[i].entities,
            message=specs[i].message,
        )
        for i in core
    )

    # Test single-constraint relaxations
    relaxations_list: list[RelaxationSuggestion] = []
    for i in core:
        sp = specs[i]
        relaxed_inst = _drop_constraint(instance, sp)
        feas = False
        if relaxed_inst is not None:
            r_res = solve_static(
                relaxed_inst,
                SolverConfig(time_limit_s=1.0, num_workers=1, random_seed=42),
            )
            feas = r_res.status in ("OPTIMAL", "FEASIBLE") and not r_res.violations
        relaxations_list.append(
            RelaxationSuggestion(
                constraint_type=sp.kind,
                entities=sp.entities,
                description=f"Relax: {sp.message}",
                feasible_if_dropped=feas,
                relax_action=sp.relax_action,
            )
        )

    min_note = (
        "Core proven minimal."
        if proven_minimal
        else "Core is NOT proven minimal (shrink time budget reached)."
    )
    summary = (
        f"Infeasible due to {len(conflicts)} conflicting constraint(s): "
        + " ".join(c.message for c in conflicts)
        + f" [{min_note}]"
    )
    _ = Constraints
    return Explanation(
        infeasible=True,
        proven_minimal=proven_minimal,
        summary=summary,
        conflicts=conflicts,
        relaxations=tuple(relaxations_list),
        elapsed_s=time.perf_counter() - t0,
    )
