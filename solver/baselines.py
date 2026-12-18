"""Baseline seating and repair methods for fair comparison against Sthira LNS."""

from __future__ import annotations

import random
import time

from solver.cpsat import SolverConfig, compute_allowed_tables, compute_soft_score, solve_static
from solver.geometry import VenueGeometry, compute_venue_geometry
from solver.model import Instance, Plan
from solver.repair import RepairConfig, RepairResult, compute_move_metrics, repair_full
from solver.validator import validate_plan


def _run_full_resolve(
    new_instance: Instance,
    prev_plan: Plan,
    cfg: RepairConfig | None,
    geometry: VenueGeometry | None,
    hint_plan: Plan | None,
    strategy_name: str,
) -> RepairResult:
    rcfg = cfg if cfg is not None else RepairConfig()
    geo = geometry if geometry is not None else compute_venue_geometry(new_instance)
    res = solve_static(
        new_instance,
        SolverConfig(
            time_limit_s=rcfg.time_limit_s,
            num_workers=rcfg.num_workers,
            random_seed=rcfg.random_seed,
            record_trace=rcfg.record_trace,
        ),
        geometry=geo,
        hint_plan=hint_plan,
    )
    if res.plan is None or res.violations:
        return RepairResult(
            status=res.status if not res.violations else "UNKNOWN",
            plan=None,
            weighted_moves=None,
            guests_moved=None,
            families_moved=None,
            soft_score=None,
            solve_time_s=res.solve_time_s,
            first_feasible_time_s=res.first_feasible_time_s,
            solution_trace=res.solution_trace,
            violations=res.violations if res.plan is not None else (),
        )
    w_moves, g_moved, f_moved = compute_move_metrics(new_instance, prev_plan, res.plan)
    s_score = compute_soft_score(new_instance, res.plan, geo)
    return RepairResult(
        status=res.status,
        plan=Plan(
            assignments=res.plan.assignments,
            metadata={
                "strategy": strategy_name,
                "status": res.status,
                "solve_time_s": round(res.solve_time_s, 4),
                "seed": rcfg.random_seed,
            },
        ),
        weighted_moves=w_moves,
        guests_moved=g_moved,
        families_moved=f_moved,
        soft_score=s_score,
        solve_time_s=res.solve_time_s,
        first_feasible_time_s=res.first_feasible_time_s,
        solution_trace=res.solution_trace,
        violations=(),
    )


def naive_full_resolve(
    new_instance: Instance,
    prev_plan: Plan,
    cfg: RepairConfig | None = None,
    geometry: VenueGeometry | None = None,
) -> RepairResult:
    """Full CP-SAT re-solve from scratch (no warm-start from prev_plan, no move penalty)."""
    return _run_full_resolve(
        new_instance, prev_plan, cfg, geometry, hint_plan=None, strategy_name="naive_full_resolve"
    )


def full_resolve_hint(
    new_instance: Instance,
    prev_plan: Plan,
    cfg: RepairConfig | None = None,
    geometry: VenueGeometry | None = None,
) -> RepairResult:
    """Full CP-SAT re-solve warm-started from prev_plan, no move penalty."""
    return _run_full_resolve(
        new_instance,
        prev_plan,
        cfg,
        geometry,
        hint_plan=prev_plan,
        strategy_name="full_resolve_hint",
    )


# Backwards-compatible alias
full_resolve = naive_full_resolve


def repair_full_hint(
    new_instance: Instance,
    prev_plan: Plan,
    cfg: RepairConfig | None = None,
    geometry: VenueGeometry | None = None,
) -> RepairResult:
    """Full-model CP-SAT repair with warm start from prev_plan and move penalty."""
    return repair_full(new_instance, prev_plan, cfg=cfg, geometry=geometry)


def greedy_insertion(
    new_instance: Instance,
    prev_plan: Plan,
    cfg: RepairConfig | None = None,
    geometry: VenueGeometry | None = None,
) -> RepairResult:
    """Keep valid previous assignments fixed; greedily insert changed/new families."""
    t0 = time.perf_counter()
    rcfg = cfg if cfg is not None else RepairConfig()
    geo = geometry if geometry is not None else compute_venue_geometry(new_instance)
    allowed = compute_allowed_tables(new_instance, geo)
    table_map = new_instance.table_map()
    fam_map = new_instance.family_map()

    assignments: dict[str, str] = {}
    loads: dict[str, int] = {t.id: 0 for t in new_instance.tables}
    to_place: list[str] = []

    for fam in new_instance.families:
        pt = prev_plan.assignments.get(fam.id)
        if (
            pt is not None
            and pt in allowed[fam.id]
            and loads[pt] + fam.seat_demand <= table_map[pt].capacity
        ):
            assignments[fam.id] = pt
            loads[pt] += fam.seat_demand
        else:
            to_place.append(fam.id)

    min_sep = new_instance.config.min_separation_m - 1e-9
    for sep in new_instance.constraints.must_separate:
        ta, tb = assignments.get(sep.a), assignments.get(sep.b)
        if ta is not None and tb is not None and (ta == tb or geo.distances[(ta, tb)] < min_sep):
            assignments.pop(sep.b)
            loads[tb] -= fam_map[sep.b].seat_demand
            to_place.append(sep.b)

    if new_instance.config.must_together_hard:
        for tog in new_instance.constraints.must_together:
            ta, tb = assignments.get(tog.a), assignments.get(tog.b)
            if (ta is not None and tb is not None and ta != tb) or (
                ta is None and tb is not None
            ):
                assignments.pop(tog.b)
                loads[tb] -= fam_map[tog.b].seat_demand
                to_place.append(tog.b)

    sep_adj: dict[str, set[str]] = {f.id: set() for f in new_instance.families}
    for sep in new_instance.constraints.must_separate:
        if sep.a in sep_adj and sep.b in sep_adj:
            sep_adj[sep.a].add(sep.b)
            sep_adj[sep.b].add(sep.a)

    aff_adj: dict[str, list[tuple[str, int]]] = {f.id: [] for f in new_instance.families}
    for edge in new_instance.constraints.affinity:
        if edge.a in aff_adj and edge.b in aff_adj:
            aff_adj[edge.a].append((edge.b, edge.w))
            aff_adj[edge.b].append((edge.a, edge.w))

    to_place = sorted(set(to_place), key=lambda fid: -fam_map[fid].seat_demand)
    for fid in to_place:
        fam = fam_map[fid]
        best_tid: str | None = None
        best_score = -1e18
        for tid in allowed[fid]:
            if loads[tid] + fam.seat_demand > table_map[tid].capacity:
                continue
            sep_ok = all(
                assignments.get(nb) is None
                or (
                    assignments[nb] != tid
                    and geo.distances[(tid, assignments[nb])] >= min_sep
                )
                for nb in sep_adj[fid]
            )
            if not sep_ok:
                continue
            score = sum(w for nb, w in aff_adj[fid] if assignments.get(nb) == tid) * 1.0
            if fam.has_cold_sensitive:
                score += new_instance.config.heater_bonus_weight * geo.tables[tid].heater_score
            if score > best_score:
                best_score = score
                best_tid = tid
        if best_tid is None:
            return RepairResult(
                status="INFEASIBLE",
                plan=None,
                weighted_moves=None,
                guests_moved=None,
                families_moved=None,
                soft_score=None,
                solve_time_s=time.perf_counter() - t0,
            )
        assignments[fid] = best_tid
        loads[best_tid] += fam.seat_demand

    plan = Plan(
        assignments=assignments,
        metadata={"strategy": "greedy_insertion", "seed": rcfg.random_seed},
    )
    violations = tuple(validate_plan(new_instance, plan, geo))
    elapsed = time.perf_counter() - t0
    if violations:
        # Explicit failure, never return an invalid plan
        return RepairResult(
            status="INFEASIBLE",
            plan=None,
            weighted_moves=None,
            guests_moved=None,
            families_moved=None,
            soft_score=None,
            solve_time_s=elapsed,
            violations=(),
        )
    w_moves, g_moved, f_moved = compute_move_metrics(new_instance, prev_plan, plan)
    s_score = compute_soft_score(new_instance, plan, geo)
    return RepairResult(
        status="FEASIBLE",
        plan=plan,
        weighted_moves=w_moves,
        guests_moved=g_moved,
        families_moved=f_moved,
        soft_score=s_score,
        solve_time_s=elapsed,
        first_feasible_time_s=elapsed,
        violations=(),
    )


def local_swap(
    new_instance: Instance,
    prev_plan: Plan,
    cfg: RepairConfig | None = None,
    geometry: VenueGeometry | None = None,
) -> RepairResult:
    """Greedy insertion + bounded random 1-move/2-swap ejection chains (no CP-SAT)."""
    t0 = time.perf_counter()
    rcfg = cfg if cfg is not None else RepairConfig()
    geo = geometry if geometry is not None else compute_venue_geometry(new_instance)
    allowed = compute_allowed_tables(new_instance, geo)
    rng = random.Random(rcfg.random_seed)

    g_res = greedy_insertion(new_instance, prev_plan, rcfg, geo)
    if g_res.plan is not None:
        curr = dict(g_res.plan.assignments)
    else:
        curr = {}
        for fam in new_instance.families:
            pt = prev_plan.assignments.get(fam.id)
            if pt is not None and pt in allowed[fam.id]:
                curr[fam.id] = pt
            elif allowed[fam.id]:
                curr[fam.id] = rng.choice(allowed[fam.id])
            else:
                return RepairResult(
                    status="INFEASIBLE",
                    plan=None,
                    weighted_moves=None,
                    guests_moved=None,
                    families_moved=None,
                    soft_score=None,
                    solve_time_s=time.perf_counter() - t0,
                )

    fam_ids = [f.id for f in new_instance.families]
    curr_plan = Plan(assignments=curr)
    curr_viols = len(validate_plan(new_instance, curr_plan, geo))
    curr_moves, _, _ = compute_move_metrics(new_instance, prev_plan, curr_plan)
    swaps_improved = False

    budget = min(rcfg.time_limit_s, 1.5)
    max_iters = 400
    for _ in range(max_iters):
        if time.perf_counter() - t0 >= budget:
            break
        if len(fam_ids) < 2:
            break
        if rng.random() < 0.5:
            fid = rng.choice(fam_ids)
            if len(allowed[fid]) <= 1:
                continue
            new_t = rng.choice(allowed[fid])
            if new_t == curr[fid]:
                continue
            cand = dict(curr)
            cand[fid] = new_t
        else:
            fa, fb = rng.sample(fam_ids, k=2)
            ta, tb = curr[fa], curr[fb]
            if ta == tb or tb not in allowed[fa] or ta not in allowed[fb]:
                continue
            cand = dict(curr)
            cand[fa] = tb
            cand[fb] = ta

        cand_plan = Plan(assignments=cand)
        cand_viols = len(validate_plan(new_instance, cand_plan, geo))
        cand_moves, _, _ = compute_move_metrics(new_instance, prev_plan, cand_plan)
        if (cand_viols < curr_viols) or (cand_viols == curr_viols == 0 and cand_moves < curr_moves):
            curr = cand
            curr_viols = cand_viols
            curr_moves = cand_moves
            swaps_improved = True

    final_plan = Plan(
        assignments=curr,
        metadata={
            "strategy": "local_swap",
            "seed": rcfg.random_seed,
            "swaps_improved": swaps_improved,
        },
    )
    violations = tuple(validate_plan(new_instance, final_plan, geo))
    elapsed = time.perf_counter() - t0
    if violations:
        return RepairResult(
            status="INFEASIBLE",
            plan=None,
            weighted_moves=None,
            guests_moved=None,
            families_moved=None,
            soft_score=None,
            solve_time_s=elapsed,
            violations=(),
        )
    w_moves, g_moved, f_moved = compute_move_metrics(new_instance, prev_plan, final_plan)
    s_score = compute_soft_score(new_instance, final_plan, geo)
    return RepairResult(
        status="FEASIBLE",
        plan=final_plan,
        weighted_moves=w_moves,
        guests_moved=g_moved,
        families_moved=f_moved,
        soft_score=s_score,
        solve_time_s=elapsed,
        first_feasible_time_s=elapsed,
        violations=(),
    )
