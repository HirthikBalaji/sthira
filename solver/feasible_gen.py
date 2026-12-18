"""Feasibility-verified synthetic instance generator wrapper."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from solver.cpsat import SolverConfig, SolveResult, solve_static
from solver.generator import generate_instance
from solver.model import Instance

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FeasibleInstanceResult:
    instance: Instance
    solve_result: SolveResult
    retries: int
    used_seed: int


def generate_feasible(
    seed: int,
    n_guests: int = 400,
    max_retries: int = 10,
    solver_config: SolverConfig | None = None,
) -> FeasibleInstanceResult:
    """Generate a synthetic instance and verify feasibility with CP-SAT, retrying on failure."""
    cfg = (
        solver_config
        if solver_config is not None
        else SolverConfig(time_limit_s=10.0, num_workers=4, random_seed=seed)
    )
    for attempt in range(max_retries + 1):
        derived_seed = seed if attempt == 0 else seed + attempt * 1009
        inst = generate_instance(n_guests=n_guests, seed=derived_seed)
        res = solve_static(inst, SolverConfig(
            time_limit_s=cfg.time_limit_s,
            num_workers=cfg.num_workers,
            random_seed=derived_seed,
            relative_gap_limit=cfg.relative_gap_limit,
        ))
        if res.status in ("OPTIMAL", "FEASIBLE") and res.plan is not None and not res.violations:
            logger.info(
                "generate_feasible(n_guests=%d, seed=%d) succeeded on attempt %d (used_seed=%d)",
                n_guests,
                seed,
                attempt,
                derived_seed,
            )
            return FeasibleInstanceResult(
                instance=inst,
                solve_result=res,
                retries=attempt,
                used_seed=derived_seed,
            )
        logger.warning(
            "generate_feasible(n_guests=%d, seed=%d) attempt %d failed: status=%s, violations=%d",
            n_guests,
            seed,
            attempt,
            res.status,
            len(res.violations),
        )
    raise RuntimeError(
        f"Failed to generate feasible instance for n_guests={n_guests}, seed={seed} "
        f"after {max_retries + 1} attempts"
    )
