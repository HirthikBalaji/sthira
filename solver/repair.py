"""Minimal-perturbation seating repair (lexicographic, weighted, and LNS)."""

from __future__ import annotations

import time
from dataclasses import dataclass

from ortools.sat.python import cp_model

from solver.cpsat import (
    OBJ_SCALE,
    SolveStatus,
    _map_status,
    _TraceCallback,
    compute_allowed_tables,
    compute_soft_score,
)
from solver.geometry import VenueGeometry, compute_venue_geometry
from solver.model import Instance, Plan
from solver.validator import Violation, validate_plan


@dataclass(frozen=True)
class RepairConfig:
    time_limit_s: float = 10.0
    num_workers: int = 2
    random_seed: int = 42
    lambda_move: float | None = None  # None -> lexicographic; float -> weighted Pareto mode
    record_trace: bool = False


@dataclass(frozen=True)
class RepairResult:
    status: SolveStatus
    plan: Plan | None
    weighted_moves: int | None
    guests_moved: int | None
    families_moved: int | None
    soft_score: float | None
    solve_time_s: float
    first_feasible_time_s: float | None = None
    solution_trace: tuple[tuple[float, float], ...] = ()
    succeeded_k: int | str | None = None
    violations: tuple[Violation, ...] = ()


def compute_move_metrics(
    instance: Instance,
    prev_plan: Plan,
    new_plan: Plan,
) -> tuple[int, int, int]:
    """Return (weighted_moves, guests_moved, families_moved). New/removed families cost 0."""
    weighted = 0
    guests = 0
    fams = 0
    for fam in instance.families:
        prev_t = prev_plan.assignments.get(fam.id)
        if prev_t is None:
            continue
        new_t = new_plan.assignments.get(fam.id)
        if new_t is not None and new_t != prev_t:
            weighted += fam.move_cost()
            guests += fam.guest_count
            fams += 1
    return weighted, guests, fams


def _solve_subproblem(
    new_instance: Instance,
    prev_plan: Plan,
    free_fids: set[str],
    geo: VenueGeometry,
    allowed: dict[str, list[str]],
    cfg: RepairConfig,
    time_budget_s: float,
    strategy_name: str,
    succeeded_k: int | str,
) -> RepairResult:
    """Solve repair over only `free_fids`, keeping all other families fixed to `prev_plan`."""
    t0 = time.perf_counter()
    fam_map = new_instance.family_map()
    table_map = new_instance.table_map()

    fixed_assignments: dict[str, str] = {}
    for fam in new_instance.families:
        if fam.id not in free_fids:
            prev_t = prev_plan.assignments.get(fam.id)
            if prev_t is None or prev_t not in allowed[fam.id]:
                return RepairResult(
                    status="INFEASIBLE",
                    plan=None,
                    weighted_moves=None,
                    guests_moved=None,
                    families_moved=None,
                    soft_score=None,
                    solve_time_s=time.perf_counter() - t0,
                )
            fixed_assignments[fam.id] = prev_t

    # Compute residual table capacities from fixed families
    residual_cap: dict[str, int] = {t.id: t.capacity for t in new_instance.tables}
    for fid, tid in fixed_assignments.items():
        residual_cap[tid] -= fam_map[fid].seat_demand
        if residual_cap[tid] < 0:
            return RepairResult(
                status="INFEASIBLE",
                plan=None,
                weighted_moves=None,
                guests_moved=None,
                families_moved=None,
                soft_score=None,
                solve_time_s=time.perf_counter() - t0,
            )

    min_sep = new_instance.config.min_separation_m - 1e-9

    # Check fixed-fixed constraints
    for sep in new_instance.constraints.must_separate:
        if sep.a in fixed_assignments and sep.b in fixed_assignments:
            ta, tb = fixed_assignments[sep.a], fixed_assignments[sep.b]
            if ta == tb or geo.distances[(ta, tb)] < min_sep:
                return RepairResult(
                    status="INFEASIBLE",
                    plan=None,
                    weighted_moves=None,
                    guests_moved=None,
                    families_moved=None,
                    soft_score=None,
                    solve_time_s=time.perf_counter() - t0,
                )

    if new_instance.config.must_together_hard:
        for tog in new_instance.constraints.must_together:
            a_fix = tog.a in fixed_assignments
            b_fix = tog.b in fixed_assignments
            if a_fix and b_fix and fixed_assignments[tog.a] != fixed_assignments[tog.b]:
                return RepairResult(
                    status="INFEASIBLE",
                    plan=None,
                    weighted_moves=None,
                    guests_moved=None,
                    families_moved=None,
                    soft_score=None,
                    solve_time_s=time.perf_counter() - t0,
                )

    # Pre-filter allowed tables for free families against residual capacity & fixed separations
    sep_by_fam: dict[str, list[str]] = {}
    for sep in new_instance.constraints.must_separate:
        sep_by_fam.setdefault(sep.a, []).append(sep.b)
        sep_by_fam.setdefault(sep.b, []).append(sep.a)

    tog_fixed_table: dict[str, str] = {}
    if new_instance.config.must_together_hard:
        for tog in new_instance.constraints.must_together:
            if tog.a in fixed_assignments and tog.b in free_fids:
                tog_fixed_table[tog.b] = fixed_assignments[tog.a]
            elif tog.b in fixed_assignments and tog.a in free_fids:
                tog_fixed_table[tog.a] = fixed_assignments[tog.b]

    free_allowed: dict[str, list[str]] = {}
    for fid in free_fids:
        fam = fam_map[fid]
        forced_t = tog_fixed_table.get(fid)
        f_list: list[str] = []
        for tid in allowed[fid]:
            if forced_t is not None and tid != forced_t:
                continue
            if fam.seat_demand > residual_cap[tid]:
                continue
            # Check must_separate against fixed families
            sep_ok = True
            for other in sep_by_fam.get(fid, ()):
                if other in fixed_assignments:
                    ot = fixed_assignments[other]
                    if tid == ot or geo.distances[(tid, ot)] < min_sep:
                        sep_ok = False
                        break
            if sep_ok:
                f_list.append(tid)
        if not f_list:
            return RepairResult(
                status="INFEASIBLE",
                plan=None,
                weighted_moves=None,
                guests_moved=None,
                families_moved=None,
                soft_score=None,
                solve_time_s=time.perf_counter() - t0,
            )
        free_allowed[fid] = f_list

    # Build smaller CP-SAT model ONLY over free_fids
    model = cp_model.CpModel()
    x: dict[tuple[str, str], cp_model.IntVar] = {}
    for fid in sorted(free_fids):
        for tid in free_allowed[fid]:
            var = model.new_bool_var(f"x_{fid}_{tid}")
            x[(fid, tid)] = var
            model.add_hint(var, 1 if prev_plan.assignments.get(fid) == tid else 0)

    # H1
    for fid in free_fids:
        model.add_exactly_one(x[(fid, tid)] for tid in free_allowed[fid])

    # H2 (residual capacity)
    free_by_table: dict[str, list[str]] = {t.id: [] for t in new_instance.tables if not t.blocked}
    for fid in free_fids:
        for tid in free_allowed[fid]:
            free_by_table[tid].append(fid)

    for tid, occ in free_by_table.items():
        if occ:
            load_e = sum(fam_map[fid].seat_demand * x[(fid, tid)] for fid in occ)
            model.add(load_e <= residual_cap[tid])

    # H5 (free-free separation)
    for sep in new_instance.constraints.must_separate:
        if sep.a in free_fids and sep.b in free_fids:
            for ta in free_allowed[sep.a]:
                for tb in free_allowed[sep.b]:
                    if ta == tb or geo.distances[(ta, tb)] < min_sep:
                        model.add(x[(sep.a, ta)] + x[(sep.b, tb)] <= 1)

    # H6 (free-free must_together)
    soft_terms: list[cp_model.LinearExprT] = []
    if new_instance.config.must_together_hard:
        for tog in new_instance.constraints.must_together:
            if tog.a in free_fids and tog.b in free_fids:
                a_set = set(free_allowed[tog.a])
                b_set = set(free_allowed[tog.b])
                for tid in a_set | b_set:
                    if tid in a_set and tid in b_set:
                        model.add(x[(tog.a, tid)] == x[(tog.b, tid)])
                    elif tid in a_set:
                        model.add(x[(tog.a, tid)] == 0)
                    else:
                        model.add(x[(tog.b, tid)] == 0)

    # Move objective expression
    move_terms: list[cp_model.LinearExprT] = []
    const_move_cost = 0
    for fid in free_fids:
        prev_t = prev_plan.assignments.get(fid)
        if prev_t is None:
            continue
        w = fam_map[fid].move_cost()
        if prev_t in free_allowed[fid]:
            move_terms.append(w * (1 - x[(fid, prev_t)]))
        else:
            const_move_cost += w
    move_expr: cp_model.LinearExprT = (
        cp_model.LinearExpr.sum(move_terms) + const_move_cost
        if move_terms
        else const_move_cost
    )

    # Soft terms for free families (with complete auxiliary hints)
    for idx, edge in enumerate(new_instance.constraints.affinity):
        a_free = edge.a in free_fids
        b_free = edge.b in free_fids
        if not a_free and not b_free:
            continue
        w_scaled = edge.w * OBJ_SCALE
        if a_free and b_free:
            common = set(free_allowed[edge.a]) & set(free_allowed[edge.b])
            for tid in common:
                z = model.new_bool_var(f"z_{idx}_{tid}")
                model.add(z <= x[(edge.a, tid)])
                model.add(z <= x[(edge.b, tid)])
                ha = prev_plan.assignments.get(edge.a) == tid
                hb = prev_plan.assignments.get(edge.b) == tid
                model.add_hint(z, 1 if (ha and hb) else 0)
                soft_terms.append(w_scaled * z)
        elif a_free:
            bt = fixed_assignments[edge.b]
            if bt in free_allowed[edge.a]:
                soft_terms.append(w_scaled * x[(edge.a, bt)])
        else:
            at = fixed_assignments[edge.a]
            if at in free_allowed[edge.b]:
                soft_terms.append(w_scaled * x[(edge.b, at)])

    if new_instance.config.heater_bonus_weight != 0.0:
        for fid in free_fids:
            if fam_map[fid].has_cold_sensitive:
                for tid in free_allowed[fid]:
                    bonus = round(
                        new_instance.config.heater_bonus_weight
                        * OBJ_SCALE
                        * geo.tables[tid].heater_score
                    )
                    if bonus != 0:
                        soft_terms.append(bonus * x[(fid, tid)])

    # Table fill imbalance penalty (consistent with compute_soft_score)
    imb_w = round(new_instance.config.imbalance_penalty_weight * OBJ_SCALE)
    unblocked = [t for t in new_instance.tables if not t.blocked]
    if imb_w > 0 and unblocked:
        total_demand = sum(f.seat_demand for f in new_instance.families)
        target = round(total_demand / len(unblocked))
        fixed_loads: dict[str, int] = {t.id: 0 for t in unblocked}
        for fid, tid in fixed_assignments.items():
            if tid in fixed_loads:
                fixed_loads[tid] += fam_map[fid].seat_demand
        for t in unblocked:
            occ = free_by_table.get(t.id, [])
            if occ:
                free_load_e = sum(fam_map[fid].seat_demand * x[(fid, t.id)] for fid in occ)
                excess = model.new_int_var(0, t.capacity, f"excess_{t.id}")
                model.add(excess >= fixed_loads[t.id] + free_load_e - target)
                hint_free_load = sum(
                    fam_map[fid].seat_demand
                    for fid in occ
                    if prev_plan.assignments.get(fid) == t.id
                )
                model.add_hint(excess, max(0, fixed_loads[t.id] + hint_free_load - target))
                soft_terms.append(-imb_w * excess)

    soft_expr: cp_model.LinearExprT = (
        cp_model.LinearExpr.sum(soft_terms) if soft_terms else 0
    )

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = cfg.num_workers
    solver.parameters.random_seed = cfg.random_seed
    cb = _TraceCallback(t0=t0, scale=OBJ_SCALE, record_trace=cfg.record_trace)

    if cfg.lambda_move is not None:
        # Weighted Pareto mode
        lam = round(cfg.lambda_move * OBJ_SCALE)
        model.maximize(cp_model.LinearExpr.weighted_sum([soft_expr, move_expr], [1, -lam]))
        solver.parameters.max_time_in_seconds = max(0.05, time_budget_s)
        cp_status = solver.solve(model, cb)
        status = _map_status(cp_status)
        if status not in ("OPTIMAL", "FEASIBLE"):
            return RepairResult(
                status=status,
                plan=None,
                weighted_moves=None,
                guests_moved=None,
                families_moved=None,
                soft_score=None,
                solve_time_s=time.perf_counter() - t0,
                first_feasible_time_s=cb.first_feasible_time_s,
                solution_trace=tuple(cb.trace),
            )
        final_assignments = dict(fixed_assignments)
        for fid in free_fids:
            for tid in free_allowed[fid]:
                if solver.boolean_value(x[(fid, tid)]):
                    final_assignments[fid] = tid
                    break
    else:
        # Lexicographic mode: Phase 1 minimise weighted moves
        p1_budget = max(0.05, time_budget_s * 0.55)
        model.minimize(move_expr)
        solver.parameters.max_time_in_seconds = p1_budget
        cp_status = solver.solve(model, cb)
        status = _map_status(cp_status)
        if status not in ("OPTIMAL", "FEASIBLE"):
            return RepairResult(
                status=status,
                plan=None,
                weighted_moves=None,
                guests_moved=None,
                families_moved=None,
                soft_score=None,
                solve_time_s=time.perf_counter() - t0,
                first_feasible_time_s=cb.first_feasible_time_s,
                solution_trace=tuple(cb.trace),
            )

        best_moves = int(round(solver.objective_value))
        p1_assignments = dict(fixed_assignments)
        for fid in free_fids:
            for tid in free_allowed[fid]:
                if solver.boolean_value(x[(fid, tid)]):
                    p1_assignments[fid] = tid
                    break

        final_assignments = p1_assignments
        remaining = time_budget_s - (time.perf_counter() - t0)
        if remaining > 0.1 and soft_terms:
            model.add(move_expr <= best_moves)
            model.maximize(soft_expr)
            for (fid, tid), var in x.items():
                model.add_hint(var, 1 if p1_assignments.get(fid) == tid else 0)
            solver2 = cp_model.CpSolver()
            solver2.parameters.num_workers = cfg.num_workers
            solver2.parameters.random_seed = cfg.random_seed
            solver2.parameters.max_time_in_seconds = remaining
            cp_status2 = solver2.solve(model)
            status2 = _map_status(cp_status2)
            if status2 in ("OPTIMAL", "FEASIBLE"):
                status = status2
                final_assignments = dict(fixed_assignments)
                for fid in free_fids:
                    for tid in free_allowed[fid]:
                        if solver2.boolean_value(x[(fid, tid)]):
                            final_assignments[fid] = tid
                            break

    elapsed = time.perf_counter() - t0
    plan = Plan(
        assignments=final_assignments,
        metadata={
            "strategy": strategy_name,
            "status": status,
            "succeeded_k": succeeded_k,
            "free_families": len(free_fids),
            "total_families": len(new_instance.families),
            "solve_time_s": round(elapsed, 4),
            "seed": cfg.random_seed,
        },
    )
    violations = tuple(validate_plan(new_instance, plan, geo))
    w_moves, g_moved, f_moved = compute_move_metrics(new_instance, prev_plan, plan)
    s_score = compute_soft_score(new_instance, plan, geo)

    # Never silently return a plan with violations
    if violations:
        return RepairResult(
            status="UNKNOWN",
            plan=None,
            weighted_moves=None,
            guests_moved=None,
            families_moved=None,
            soft_score=None,
            solve_time_s=elapsed,
            first_feasible_time_s=cb.first_feasible_time_s,
            solution_trace=tuple(cb.trace),
            succeeded_k=succeeded_k,
            violations=violations,
        )

    _ = table_map
    return RepairResult(
        status=status,
        plan=plan,
        weighted_moves=w_moves,
        guests_moved=g_moved,
        families_moved=f_moved,
        soft_score=s_score,
        solve_time_s=elapsed,
        first_feasible_time_s=cb.first_feasible_time_s,
        solution_trace=tuple(cb.trace),
        succeeded_k=succeeded_k,
        violations=(),
    )


def repair_full(
    new_instance: Instance,
    prev_plan: Plan,
    cfg: RepairConfig | None = None,
    geometry: VenueGeometry | None = None,
) -> RepairResult:
    """Full-model repair with warm start from prev_plan."""
    rcfg = cfg if cfg is not None else RepairConfig()
    geo = geometry if geometry is not None else compute_venue_geometry(new_instance)
    allowed = compute_allowed_tables(new_instance, geo)
    all_fids = {f.id for f in new_instance.families}
    return _solve_subproblem(
        new_instance=new_instance,
        prev_plan=prev_plan,
        free_fids=all_fids,
        geo=geo,
        allowed=allowed,
        cfg=rcfg,
        time_budget_s=rcfg.time_limit_s,
        strategy_name="repair_full_hint",
        succeeded_k="full",
    )


def _find_seed_families(
    new_instance: Instance,
    prev_plan: Plan,
    geo: VenueGeometry,
    allowed: dict[str, list[str]],
) -> set[str]:
    """Identify families affected by the change event or currently violating any hard rule."""
    fam_map = new_instance.family_map()
    seeds: set[str] = set()
    table_loads: dict[str, int] = {t.id: 0 for t in new_instance.tables}
    table_occ: dict[str, list[str]] = {t.id: [] for t in new_instance.tables}

    for fam in new_instance.families:
        pt = prev_plan.assignments.get(fam.id)
        if pt is None or pt not in allowed[fam.id]:
            seeds.add(fam.id)
        else:
            table_loads[pt] += fam.seat_demand
            table_occ[pt].append(fam.id)

    for t in new_instance.tables:
        if table_loads[t.id] > t.capacity:
            seeds.update(table_occ[t.id])

    min_sep = new_instance.config.min_separation_m - 1e-9
    for sep in new_instance.constraints.must_separate:
        ta = prev_plan.assignments.get(sep.a)
        tb = prev_plan.assignments.get(sep.b)
        if ta is None or tb is None or ta == tb or geo.distances.get((ta, tb), 0.0) < min_sep:
            if sep.a in fam_map:
                seeds.add(sep.a)
            if sep.b in fam_map:
                seeds.add(sep.b)

    if new_instance.config.must_together_hard:
        for tog in new_instance.constraints.must_together:
            ta = prev_plan.assignments.get(tog.a)
            tb = prev_plan.assignments.get(tog.b)
            if ta is None or tb is None or ta != tb:
                if tog.a in fam_map:
                    seeds.add(tog.a)
                if tog.b in fam_map:
                    seeds.add(tog.b)

    return seeds


def _expand_neighbourhood(
    new_instance: Instance,
    prev_plan: Plan,
    geo: VenueGeometry,
    base_fids: set[str],
    hops: int,
) -> set[str]:
    """Expand freed families by k hops over affinity, same-table, and nearby tables."""
    fam_map = new_instance.family_map()
    aff_adj: dict[str, set[str]] = {f.id: set() for f in new_instance.families}
    for e in new_instance.constraints.affinity:
        if e.a in aff_adj and e.b in aff_adj:
            aff_adj[e.a].add(e.b)
            aff_adj[e.b].add(e.a)

    tog_adj: dict[str, set[str]] = {f.id: set() for f in new_instance.families}
    for t in new_instance.constraints.must_together:
        if t.a in tog_adj and t.b in tog_adj:
            tog_adj[t.a].add(t.b)
            tog_adj[t.b].add(t.a)

    by_table: dict[str, list[str]] = {t.id: [] for t in new_instance.tables}
    for fam in new_instance.families:
        pt = prev_plan.assignments.get(fam.id)
        if pt in by_table:
            by_table[pt].append(fam.id)

    # Precompute nearest 4 tables per table
    nearest_tables: dict[str, list[str]] = {}
    unblocked_ids = [t.id for t in new_instance.tables if not t.blocked]
    for tid in unblocked_ids:
        sorted_t = sorted(unblocked_ids, key=lambda o: geo.distances[(tid, o)])
        nearest_tables[tid] = sorted_t[:5]

    free = set(base_fids)
    # Also include families at tables with spare capacity so new families have places to swap into
    if not free:
        for tab in new_instance.tables:
            if not tab.blocked:
                used = sum(fam_map[fid].seat_demand for fid in by_table[tab.id])
                if tab.capacity - used >= 2:
                    free.update(by_table[tab.id])
                    if len(free) >= 8:
                        break

    for _ in range(hops):
        frontier = set(free)
        for fid in list(free):
            frontier.update(aff_adj.get(fid, ()))
            frontier.update(tog_adj.get(fid, ()))
            pt = prev_plan.assignments.get(fid)
            if pt is not None:
                frontier.update(by_table.get(pt, ()))
                for nt in nearest_tables.get(pt, ()):
                    frontier.update(by_table.get(nt, ()))
        free = frontier

    # Close under must_together
    changed = True
    while changed:
        changed = False
        for fid in list(free):
            for nb in tog_adj.get(fid, ()):
                if nb not in free:
                    free.add(nb)
                    changed = True

    return free


def repair_lns(
    new_instance: Instance,
    prev_plan: Plan,
    cfg: RepairConfig | None = None,
    geometry: VenueGeometry | None = None,
) -> RepairResult:
    """LNS repair with widening neighbourhoods (k=1 -> k=2 -> full)."""
    t0 = time.perf_counter()
    rcfg = cfg if cfg is not None else RepairConfig()
    geo = geometry if geometry is not None else compute_venue_geometry(new_instance)
    allowed = compute_allowed_tables(new_instance, geo)

    # Fast path: if prev_plan already satisfies all hard constraints on new_instance
    # and we're in lexicographic mode, 0 moves is optimal on move count.
    kept_assignments = {
        f.id: prev_plan.assignments[f.id]
        for f in new_instance.families
        if f.id in prev_plan.assignments
    }
    if len(kept_assignments) == len(new_instance.families):
        kept_plan = Plan(assignments=kept_assignments)
        if not validate_plan(new_instance, kept_plan, geo):
            s_score = compute_soft_score(new_instance, kept_plan, geo)
            return RepairResult(
                status="OPTIMAL",
                plan=Plan(
                    assignments=kept_assignments,
                    metadata={
                        "strategy": "repair_lns",
                        "status": "OPTIMAL",
                        "succeeded_k": 0,
                        "solve_time_s": round(time.perf_counter() - t0, 4),
                    },
                ),
                weighted_moves=0,
                guests_moved=0,
                families_moved=0,
                soft_score=s_score,
                solve_time_s=time.perf_counter() - t0,
                succeeded_k=0,
                violations=(),
            )

    seeds = _find_seed_families(new_instance, prev_plan, geo, allowed)
    total_fams = len(new_instance.families)

    for k, frac in ((1, 0.30), (2, 0.30)):
        remaining = rcfg.time_limit_s - (time.perf_counter() - t0)
        if remaining <= 0.05:
            break
        free_fids = _expand_neighbourhood(new_instance, prev_plan, geo, seeds, hops=k)
        if len(free_fids) >= total_fams:
            break
        res = _solve_subproblem(
            new_instance=new_instance,
            prev_plan=prev_plan,
            free_fids=free_fids,
            geo=geo,
            allowed=allowed,
            cfg=rcfg,
            time_budget_s=min(remaining, max(0.2, rcfg.time_limit_s * frac)),
            strategy_name="repair_lns",
            succeeded_k=k,
        )
        if res.status in ("OPTIMAL", "FEASIBLE") and res.plan is not None and not res.violations:
            return RepairResult(
                status=res.status,
                plan=res.plan,
                weighted_moves=res.weighted_moves,
                guests_moved=res.guests_moved,
                families_moved=res.families_moved,
                soft_score=res.soft_score,
                solve_time_s=time.perf_counter() - t0,
                succeeded_k=k,
                violations=(),
            )

    # Full-model fallback with remaining budget
    remaining = max(0.1, rcfg.time_limit_s - (time.perf_counter() - t0))
    res_full = _solve_subproblem(
        new_instance=new_instance,
        prev_plan=prev_plan,
        free_fids={f.id for f in new_instance.families},
        geo=geo,
        allowed=allowed,
        cfg=rcfg,
        time_budget_s=remaining,
        strategy_name="repair_lns",
        succeeded_k="full",
    )
    return RepairResult(
        status=res_full.status,
        plan=res_full.plan,
        weighted_moves=res_full.weighted_moves,
        guests_moved=res_full.guests_moved,
        families_moved=res_full.families_moved,
        soft_score=res_full.soft_score,
        solve_time_s=time.perf_counter() - t0,
        succeeded_k="full" if res_full.plan is not None else None,
        violations=res_full.violations,
    )
