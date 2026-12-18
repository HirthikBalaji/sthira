"""CP-SAT static seating model and solver for Sthira."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

from ortools.sat.python import cp_model

from solver.geometry import VenueGeometry, compute_venue_geometry
from solver.model import Instance, Plan
from solver.validator import Violation, validate_plan

SolveStatus = Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"]
OBJ_SCALE = 100


@dataclass(frozen=True)
class SolverConfig:
    time_limit_s: float = 10.0
    num_workers: int = 4
    random_seed: int = 42
    log_search_progress: bool = False
    relative_gap_limit: float = 0.0
    record_trace: bool = False


@dataclass(frozen=True)
class SolveResult:
    status: SolveStatus
    plan: Plan | None
    objective_value: float | None
    best_bound: float | None
    solve_time_s: float
    first_feasible_time_s: float | None = None
    solution_trace: tuple[tuple[float, float], ...] = ()
    model_num_vars: int = 0
    model_num_constraints: int = 0
    violations: tuple[Violation, ...] = ()


class _TraceCallback(cp_model.CpSolverSolutionCallback):
    """Records time to first feasible solution and (time, objective) trace."""

    def __init__(self, t0: float, scale: int, record_trace: bool) -> None:
        super().__init__()
        self._t0 = t0
        self._scale = scale
        self._record_trace = record_trace
        self.first_feasible_time_s: float | None = None
        self.trace: list[tuple[float, float]] = []

    def on_solution_callback(self) -> None:
        dt = time.perf_counter() - self._t0
        if self.first_feasible_time_s is None:
            self.first_feasible_time_s = dt
        if self._record_trace:
            self.trace.append((round(dt, 4), round(self.objective_value / self._scale, 4)))


def compute_allowed_tables(
    instance: Instance,
    geometry: VenueGeometry,
) -> dict[str, list[str]]:
    """Pre-filter allowed (family, table) pairs using H3, H4, H7, H8, and capacity."""
    fixed_map = {f.family: f.table for f in instance.constraints.fixed}
    allowed: dict[str, list[str]] = {}

    for fam in instance.families:
        pinned_table = fixed_map.get(fam.id)
        fam_allowed: list[str] = []
        for t in instance.tables:
            if t.blocked:
                continue
            if pinned_table is not None and t.id != pinned_table:
                continue
            if fam.seat_demand > t.capacity:
                continue
            t_geo = geometry.tables[t.id]
            if fam.has_cold_sensitive and t_geo.draught_score > instance.config.draught_threshold:
                continue
            if fam.has_wheelchair and not t_geo.wheelchair_reachable:
                continue
            fam_allowed.append(t.id)
        allowed[fam.id] = fam_allowed
    return allowed


def compute_soft_score(
    instance: Instance,
    plan: Plan,
    geometry: VenueGeometry | None = None,
) -> float:
    """Compute the exact soft objective value of a plan (in unscaled units)."""
    geo = geometry if geometry is not None else compute_venue_geometry(instance)
    score = 0.0

    for edge in instance.constraints.affinity:
        ta = plan.assignments.get(edge.a)
        tb = plan.assignments.get(edge.b)
        if ta is not None and ta == tb:
            score += float(edge.w)

    if not instance.config.must_together_hard:
        for tog in instance.constraints.must_together:
            ta = plan.assignments.get(tog.a)
            tb = plan.assignments.get(tog.b)
            if ta is not None and ta == tb:
                score += 50.0

    for fam in instance.families:
        if fam.has_cold_sensitive:
            tid = plan.assignments.get(fam.id)
            if tid is not None:
                score += instance.config.heater_bonus_weight * geo.tables[tid].heater_score

    unblocked = [t for t in instance.tables if not t.blocked]
    if unblocked:
        total_demand = sum(f.seat_demand for f in instance.families)
        target = round(total_demand / len(unblocked))
        loads: dict[str, int] = {t.id: 0 for t in unblocked}
        for fam in instance.families:
            tid = plan.assignments.get(fam.id)
            if tid in loads:
                loads[tid] += fam.seat_demand
        for load in loads.values():
            if load > target:
                score -= instance.config.imbalance_penalty_weight * (load - target)

    if instance.config.side_mixing_weight > 0.0:
        table_sides: dict[str, set[str]] = {t.id: set() for t in unblocked}
        for fam in instance.families:
            tid = plan.assignments.get(fam.id)
            if tid in table_sides and fam.side in ("bride", "groom"):
                table_sides[tid].add(fam.side)
        for sides in table_sides.values():
            if "bride" in sides and "groom" in sides:
                score += instance.config.side_mixing_weight

    return score


def _map_status(cp_status: int | cp_model.CpSolverStatus) -> SolveStatus:
    if cp_status == cp_model.OPTIMAL:
        return "OPTIMAL"
    if cp_status == cp_model.FEASIBLE:
        return "FEASIBLE"
    if cp_status == cp_model.INFEASIBLE:
        return "INFEASIBLE"
    return "UNKNOWN"


def _build_greedy_hint(
    instance: Instance,
    geometry: VenueGeometry,
    allowed: dict[str, list[str]],
) -> Plan | None:
    """Fast constructive greedy hint respecting H1-H8 when possible."""
    table_map = instance.table_map()
    fam_map = instance.family_map()
    loads: dict[str, int] = {t.id: 0 for t in instance.tables}
    assignments: dict[str, str] = {}

    # Build must_together union-find / groups
    parent: dict[str, str] = {f.id: f.id for f in instance.families}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for tog in instance.constraints.must_together:
        if instance.config.must_together_hard and tog.a in parent and tog.b in parent:
            ra, rb = find(tog.a), find(tog.b)
            if ra != rb:
                parent[rb] = ra

    groups_by_root: dict[str, list[str]] = {}
    for f in instance.families:
        groups_by_root.setdefault(find(f.id), []).append(f.id)

    sep_neighbors: dict[str, set[str]] = {f.id: set() for f in instance.families}
    for sep in instance.constraints.must_separate:
        if sep.a in sep_neighbors and sep.b in sep_neighbors:
            sep_neighbors[sep.a].add(sep.b)
            sep_neighbors[sep.b].add(sep.a)

    fixed_map = {f.family: f.table for f in instance.constraints.fixed}

    def group_priority(fids: list[str]) -> tuple[int, int, int, int]:
        has_fix = int(any(fid in fixed_map for fid in fids))
        has_wc = int(any(fam_map[fid].has_wheelchair for fid in fids))
        has_cold = int(any(fam_map[fid].has_cold_sensitive for fid in fids))
        demand = sum(fam_map[fid].seat_demand for fid in fids)
        return (-has_fix, -has_wc, -has_cold, -demand)

    ordered_groups = sorted(groups_by_root.values(), key=group_priority)
    min_sep = instance.config.min_separation_m - 1e-9

    for fids in ordered_groups:
        # Common allowed tables for the whole must-together group
        common_tables = set(allowed[fids[0]])
        for fid in fids[1:]:
            common_tables &= set(allowed[fid])
        demand = sum(fam_map[fid].seat_demand for fid in fids)

        best_tid: str | None = None
        best_score = -1e18
        for tid in common_tables:
            if loads[tid] + demand > table_map[tid].capacity:
                continue
            # Check must_separate against already-placed families
            sep_ok = True
            for fid in fids:
                for other in sep_neighbors[fid]:
                    other_tid = assignments.get(other)
                    if other_tid is not None and (
                        other_tid == tid or geometry.distances[(tid, other_tid)] < min_sep
                    ):
                        sep_ok = False
                        break
                if not sep_ok:
                    break
            if not sep_ok:
                continue

            # Prefer tables with room and good heater score for cold-sensitive families
            slack = table_map[tid].capacity - (loads[tid] + demand)
            heat = geometry.tables[tid].heater_score if any(
                fam_map[fid].has_cold_sensitive for fid in fids
            ) else 0.0
            score = heat * 10.0 - slack * 0.1
            if score > best_score:
                best_score = score
                best_tid = tid

        if best_tid is None:
            return None
        for fid in fids:
            assignments[fid] = best_tid
        loads[best_tid] += demand

    return Plan(assignments=assignments, metadata={"strategy": "greedy_hint"})


def solve_static(
    instance: Instance,
    solver_config: SolverConfig | None = None,
    geometry: VenueGeometry | None = None,
    hint_plan: Plan | None = None,
) -> SolveResult:
    """Build and solve the static CP-SAT seating model."""
    t0 = time.perf_counter()
    cfg = solver_config if solver_config is not None else SolverConfig()
    geo = geometry if geometry is not None else compute_venue_geometry(instance)
    allowed = compute_allowed_tables(instance, geo)

    # Fast check: if any family has no allowed tables, immediately infeasible
    for fam in instance.families:
        if not allowed[fam.id]:
            return SolveResult(
                status="INFEASIBLE",
                plan=None,
                objective_value=None,
                best_bound=None,
                solve_time_s=time.perf_counter() - t0,
            )

    model = cp_model.CpModel()
    x: dict[tuple[str, str], cp_model.IntVar] = {}
    for fam in instance.families:
        for tid in allowed[fam.id]:
            x[(fam.id, tid)] = model.new_bool_var(f"x_{fam.id}_{tid}")

    effective_hint = (
        hint_plan if hint_plan is not None else _build_greedy_hint(instance, geo, allowed)
    )
    if effective_hint is not None:
        for (fid, tid), var in x.items():
            model.add_hint(var, 1 if effective_hint.assignments.get(fid) == tid else 0)

    # H1: Each family assigned to exactly one allowed table
    for fam in instance.families:
        model.add_exactly_one(x[(fam.id, tid)] for tid in allowed[fam.id])

    # H2: Table capacity
    unblocked = [t for t in instance.tables if not t.blocked]
    fams_by_table: dict[str, list[str]] = {t.id: [] for t in unblocked}
    for fam in instance.families:
        for tid in allowed[fam.id]:
            fams_by_table[tid].append(fam.id)

    fam_map = instance.family_map()
    table_loads: dict[str, cp_model.LinearExprT] = {}
    for t in unblocked:
        occ_fids = fams_by_table[t.id]
        if occ_fids:
            load_expr = sum(fam_map[fid].seat_demand * x[(fid, t.id)] for fid in occ_fids)
            model.add(load_expr <= t.capacity)
            table_loads[t.id] = load_expr
        else:
            table_loads[t.id] = 0

    # H5: Must-separate (not same table AND distance >= min_separation_m)
    min_sep = instance.config.min_separation_m - 1e-9
    for sep in instance.constraints.must_separate:
        a_tables = allowed.get(sep.a, [])
        b_tables = allowed.get(sep.b, [])
        for ta in a_tables:
            for tb in b_tables:
                if ta == tb or geo.distances[(ta, tb)] < min_sep:
                    model.add(x[(sep.a, ta)] + x[(sep.b, tb)] <= 1)

    # H6: Must-together
    soft_obj_terms: list[cp_model.LinearExprT] = []
    if instance.config.must_together_hard:
        for tog in instance.constraints.must_together:
            a_set = set(allowed.get(tog.a, []))
            b_set = set(allowed.get(tog.b, []))
            for tid in a_set | b_set:
                if tid in a_set and tid in b_set:
                    model.add(x[(tog.a, tid)] == x[(tog.b, tid)])
                elif tid in a_set:
                    model.add(x[(tog.a, tid)] == 0)
                else:
                    model.add(x[(tog.b, tid)] == 0)
    else:
        for idx, tog in enumerate(instance.constraints.must_together):
            common = set(allowed.get(tog.a, [])) & set(allowed.get(tog.b, []))
            for tid in common:
                zt = model.new_bool_var(f"ztog_{idx}_{tid}")
                model.add(zt <= x[(tog.a, tid)])
                model.add(zt <= x[(tog.b, tid)])
                soft_obj_terms.append(50 * OBJ_SCALE * zt)

    # Soft objective: sparse affinity edges
    for idx, edge in enumerate(instance.constraints.affinity):
        common = set(allowed.get(edge.a, [])) & set(allowed.get(edge.b, []))
        w_scaled = edge.w * OBJ_SCALE
        for tid in common:
            z = model.new_bool_var(f"z_{idx}_{tid}")
            model.add(z <= x[(edge.a, tid)])
            model.add(z <= x[(edge.b, tid)])
            if effective_hint is not None:
                h_a = effective_hint.assignments.get(edge.a) == tid
                h_b = effective_hint.assignments.get(edge.b) == tid
                model.add_hint(z, 1 if (h_a and h_b) else 0)
            soft_obj_terms.append(w_scaled * z)

    # Soft objective: cold-sensitive near heaters
    if instance.config.heater_bonus_weight != 0.0:
        for fam in instance.families:
            if fam.has_cold_sensitive:
                for tid in allowed[fam.id]:
                    bonus = round(
                        instance.config.heater_bonus_weight
                        * OBJ_SCALE
                        * geo.tables[tid].heater_score
                    )
                    if bonus != 0:
                        soft_obj_terms.append(bonus * x[(fam.id, tid)])

    # Soft objective: table fill imbalance penalty
    imb_w = round(instance.config.imbalance_penalty_weight * OBJ_SCALE)
    if imb_w > 0 and unblocked:
        total_demand = sum(f.seat_demand for f in instance.families)
        target = round(total_demand / len(unblocked))
        hint_loads: dict[str, int] = {t.id: 0 for t in unblocked}
        if effective_hint is not None:
            for fam in instance.families:
                ht = effective_hint.assignments.get(fam.id)
                if ht in hint_loads:
                    hint_loads[ht] += fam.seat_demand
        for t in unblocked:
            if fams_by_table[t.id]:
                excess = model.new_int_var(0, t.capacity, f"excess_{t.id}")
                model.add(excess >= table_loads[t.id] - target)
                if effective_hint is not None:
                    model.add_hint(excess, max(0, hint_loads[t.id] - target))
                soft_obj_terms.append(-imb_w * excess)

    # Soft objective: optional side mixing
    mix_w = round(instance.config.side_mixing_weight * OBJ_SCALE)
    if mix_w > 0 and unblocked:
        for t in unblocked:
            bride_vars = [
                x[(fid, t.id)] for fid in fams_by_table[t.id] if fam_map[fid].side == "bride"
            ]
            groom_vars = [
                x[(fid, t.id)] for fid in fams_by_table[t.id] if fam_map[fid].side == "groom"
            ]
            if bride_vars and groom_vars:
                hb = model.new_bool_var(f"hb_{t.id}")
                hg = model.new_bool_var(f"hg_{t.id}")
                model.add_max_equality(hb, bride_vars)
                model.add_max_equality(hg, groom_vars)
                both = model.new_bool_var(f"mix_{t.id}")
                model.add(both <= hb)
                model.add(both <= hg)
                soft_obj_terms.append(mix_w * both)

    if soft_obj_terms:
        model.maximize(sum(soft_obj_terms))

    # Symmetry breaking only where valid (no must_separate distance asymmetry, no fixed pins)
    if not instance.constraints.must_separate and unblocked:
        fixed_tables = {f.table for f in instance.constraints.fixed}
        groups: dict[tuple[int, bool, bool, int], list[str]] = {}
        for t in unblocked:
            if t.id in fixed_tables:
                continue
            tg = geo.tables[t.id]
            key = (
                t.capacity,
                tg.draught_score <= instance.config.draught_threshold,
                tg.wheelchair_reachable,
                round(tg.heater_score * 100),
            )
            groups.setdefault(key, []).append(t.id)
        for tids in groups.values():
            for i in range(len(tids) - 1):
                model.add(table_loads[tids[i]] >= table_loads[tids[i + 1]])

    num_vars = len(model.proto.variables)
    num_constraints = len(model.proto.constraints)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = cfg.time_limit_s
    solver.parameters.num_workers = cfg.num_workers
    solver.parameters.random_seed = cfg.random_seed
    solver.parameters.log_search_progress = cfg.log_search_progress
    if cfg.relative_gap_limit > 0.0:
        solver.parameters.relative_gap_limit = cfg.relative_gap_limit

    callback = _TraceCallback(t0=t0, scale=OBJ_SCALE, record_trace=cfg.record_trace)
    cp_status = solver.solve(model, callback)
    status = _map_status(cp_status)
    elapsed = time.perf_counter() - t0

    if status not in ("OPTIMAL", "FEASIBLE"):
        return SolveResult(
            status=status,
            plan=None,
            objective_value=None,
            best_bound=None,
            solve_time_s=elapsed,
            first_feasible_time_s=callback.first_feasible_time_s,
            solution_trace=tuple(callback.trace),
            model_num_vars=num_vars,
            model_num_constraints=num_constraints,
        )

    assignments: dict[str, str] = {}
    for fam in instance.families:
        for tid in allowed[fam.id]:
            if solver.boolean_value(x[(fam.id, tid)]):
                assignments[fam.id] = tid
                break

    plan = Plan(
        assignments=assignments,
        metadata={
            "strategy": "static",
            "status": status,
            "solve_time_s": round(elapsed, 4),
            "seed": cfg.random_seed,
        },
    )
    violations = tuple(validate_plan(instance, plan, geo))
    obj_val = solver.objective_value / OBJ_SCALE if soft_obj_terms else 0.0
    bound_val = solver.best_objective_bound / OBJ_SCALE if soft_obj_terms else 0.0

    return SolveResult(
        status=status,
        plan=plan,
        objective_value=obj_val,
        best_bound=bound_val,
        solve_time_s=elapsed,
        first_feasible_time_s=callback.first_feasible_time_s,
        solution_trace=tuple(callback.trace),
        model_num_vars=num_vars,
        model_num_constraints=num_constraints,
        violations=violations,
    )
