"""Seeded synthetic wedding seating instance generator (synthetic data only)."""

from __future__ import annotations

import math
import random

from solver.geometry import compute_venue_geometry
from solver.model import (
    AffinityEdge,
    AgeBand,
    Config,
    Constraints,
    Family,
    FixedConstraint,
    Instance,
    Member,
    Obstacle,
    PairConstraint,
    Point,
    SideType,
    Table,
    Venue,
    Zone,
)


def _sample_family_size(rng: random.Random) -> int:
    """Realistic family size distribution: mostly 2-5, some 1, few 6-8."""
    r = rng.random()
    if r < 0.08:
        return 1
    if r < 0.30:
        return 2
    if r < 0.55:
        return 3
    if r < 0.80:
        return 4
    if r < 0.92:
        return 5
    if r < 0.97:
        return 6
    if r < 0.99:
        return 7
    return 8


def generate_instance(
    n_guests: int = 400,
    seed: int = 42,
    table_capacity_min: int = 8,
    table_capacity_max: int = 12,
) -> Instance:
    """Generate a reproducible, synthetic, geometrically realistic wedding instance."""
    if n_guests < 10:
        raise ValueError("n_guests must be >= 10")
    rng = random.Random(seed)

    # Scale venue dimensions with guest count so aisles stay wheelchair-accessible
    target_seats = int(math.ceil(n_guests * 1.22))
    avg_cap = (table_capacity_min + table_capacity_max) / 2.0
    n_tables = max(4, int(math.ceil(target_seats / avg_cap)) + 2)

    cols = max(3, int(math.ceil(math.sqrt(n_tables * 1.3))))
    rows = max(2, int(math.ceil(n_tables / cols)))
    spacing_x = 4.6
    spacing_y = 4.6
    margin_x = 5.0
    margin_y = 4.5
    width_m = round(max(24.0, margin_x * 2 + (cols - 1) * spacing_x + 4.0), 1)
    height_m = round(max(20.0, margin_y * 2 + (rows - 1) * spacing_y + 4.0), 1)

    entrances = (Point(x=1.5, y=round(height_m / 2.0, 1)),)
    # Stage / pillar obstacle on the right or top-center edge, away from table grid
    obstacles = (
        Obstacle(x=round(width_m - 3.5, 1), y=round(height_m * 0.35, 1), w=2.5, h=4.0),
    )

    draught_zone = Zone(
        id="Z_DRAUGHT_DOOR",
        type="draught",
        polygon=(
            (0.0, max(0.0, height_m / 2.0 - 5.0)),
            (4.5, max(0.0, height_m / 2.0 - 5.0)),
            (4.5, min(height_m, height_m / 2.0 + 5.0)),
            (0.0, min(height_m, height_m / 2.0 + 5.0)),
        ),
    )
    heater_zone = Zone(
        id="Z_HEATER_STAGE",
        type="heater",
        polygon=(
            (max(0.0, width_m - 9.0), max(0.0, height_m * 0.25)),
            (max(0.0, width_m - 4.0), max(0.0, height_m * 0.25)),
            (max(0.0, width_m - 4.0), min(height_m, height_m * 0.75)),
            (max(0.0, width_m - 9.0), min(height_m, height_m * 0.75)),
        ),
    )
    venue = Venue(
        width_m=width_m,
        height_m=height_m,
        grid_resolution_m=0.5,
        entrances=entrances,
        obstacles=obstacles,
        zones=(draught_zone, heater_zone),
    )

    tables: list[Table] = []
    t_idx = 1
    for r in range(rows):
        for c in range(cols):
            if len(tables) >= n_tables:
                break
            tx = round(margin_x + c * spacing_x, 2)
            ty = round(margin_y + r * spacing_y, 2)
            cap = rng.randint(table_capacity_min, table_capacity_max)
            tables.append(Table(id=f"T{t_idx}", x=tx, y=ty, capacity=cap))
            t_idx += 1

    # Generate synthetic families summing to exactly n_guests
    sizes: list[int] = []
    total = 0
    while total < n_guests:
        s = _sample_family_size(rng)
        if total + s > n_guests:
            s = n_guests - total
        sizes.append(s)
        total += s

    # Decide which families have cold-sensitive elders (~15%) and wheelchair users (~2%, min 1)
    n_fams = len(sizes)
    cold_indices = set(
        rng.sample(range(n_fams), k=max(1, min(n_fams, int(round(0.15 * n_fams)))))
    )
    wc_count = max(1, int(round(0.02 * n_fams)))
    # Prefer families with size <= 6 so seat_demand <= min table capacity
    wc_candidates = [i for i, s in enumerate(sizes) if s <= table_capacity_min - 1]
    if not wc_candidates:
        wc_candidates = list(range(n_fams))
    wc_indices = set(rng.sample(wc_candidates, k=min(wc_count, len(wc_candidates))))

    families: list[Family] = []
    g_idx = 1
    for idx, fsize in enumerate(sizes):
        side: SideType = "bride" if idx % 2 == 0 else "groom"
        members: list[Member] = []
        for m_i in range(fsize):
            is_wc = (idx in wc_indices) and (m_i == 0)
            is_cold = (idx in cold_indices) and (m_i == 0)
            age: AgeBand = (
                "elder"
                if is_cold
                else ("child" if m_i >= 2 and rng.random() < 0.4 else "adult")
            )
            members.append(
                Member(
                    id=f"G{g_idx}",
                    age_band=age,
                    wheelchair=is_wc,
                    cold_sensitive=is_cold,
                )
            )
            g_idx += 1
        families.append(Family(id=f"F{idx + 1}", side=side, members=tuple(members)))

    config = Config()
    geo = compute_venue_geometry(
        Instance(venue=venue, tables=tuple(tables), families=tuple(families), config=config)
    )

    # Community-structured sparse affinity graph (clusters of 4-7 families)
    affinities: list[AffinityEdge] = []
    cluster_size = 5
    for start in range(0, n_fams, cluster_size):
        end = min(n_fams, start + cluster_size)
        for i in range(start, end):
            for j in range(i + 1, end):
                if rng.random() < 0.55:
                    affinities.append(
                        AffinityEdge(
                            a=families[i].id,
                            b=families[j].id,
                            w=rng.randint(2, 10),
                        )
                    )

    # Fixed VIP pins on safe (low-draught, wheelchair-reachable) tables
    safe_tables = [
        t
        for t in tables
        if geo.tables[t.id].draught_score <= config.draught_threshold
        and geo.tables[t.id].wheelchair_reachable
    ]
    fixed: list[FixedConstraint] = []
    pinned_fams: set[str] = set()
    pinned_tables: set[str] = set()
    if safe_tables and n_fams >= 4:
        n_fixed = min(2, len(safe_tables))
        chosen_tables = rng.sample(safe_tables, k=n_fixed)
        # Pick medium families that fit easily
        fit_fams = [f for f in families if f.seat_demand <= 5]
        chosen_fams = rng.sample(fit_fams, k=min(n_fixed, len(fit_fams)))
        for fam, tab in zip(chosen_fams, chosen_tables, strict=True):
            fixed.append(FixedConstraint(family=fam.id, table=tab.id))
            pinned_fams.add(fam.id)
            pinned_tables.add(tab.id)

    # Must-together pairs (ensure combined seat_demand <= table_capacity_min and neither is pinned)
    must_together: list[PairConstraint] = []
    tog_pool = [f for f in families if f.id not in pinned_fams and f.seat_demand <= 4]
    if len(tog_pool) >= 4:
        n_tog = min(2, len(tog_pool) // 2)
        for k in range(n_tog):
            fa = tog_pool[2 * k]
            fb = tog_pool[2 * k + 1]
            if fa.seat_demand + fb.seat_demand <= table_capacity_min:
                must_together.append(PairConstraint(a=fa.id, b=fb.id, reason="close relatives"))
                pinned_fams.add(fa.id)
                pinned_fams.add(fb.id)

    # Must-separate pairs (never include pinned or must-together families)
    must_separate: list[PairConstraint] = []
    sep_pool = [f for f in families if f.id not in pinned_fams]
    n_sep = min(max(1, n_guests // 100), len(sep_pool) // 2)
    for k in range(n_sep):
        fa = sep_pool[2 * k]
        fb = sep_pool[2 * k + 1]
        must_separate.append(PairConstraint(a=fa.id, b=fb.id, reason="family dispute"))

    return Instance(
        schema_version=1,
        venue=venue,
        tables=tuple(tables),
        families=tuple(families),
        constraints=Constraints(
            must_separate=tuple(must_separate),
            must_together=tuple(must_together),
            fixed=tuple(fixed),
            affinity=tuple(affinities),
        ),
        config=config,
        seed=seed,
    )
