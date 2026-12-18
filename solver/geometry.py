"""Floor plan geometry: draught/heater scoring and wheelchair reachability BFS."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from solver.model import Config, Instance, Table, Venue

DRAUGHT_DECAY_M = 5.0
HEATER_DECAY_M = 6.0


@dataclass(frozen=True)
class TableGeometry:
    table_id: str
    draught_score: float
    heater_score: float
    wheelchair_reachable: bool


@dataclass(frozen=True)
class VenueGeometry:
    tables: dict[str, TableGeometry]
    distances: dict[tuple[str, str], float]


def _point_in_polygon(px: float, py: float, polygon: tuple[tuple[float, float], ...]) -> bool:
    """Ray-casting point-in-polygon test."""
    n = len(polygon)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > py) != (yj > py)) and (
            px < (xj - xi) * (py - yi) / (yj - yi + 1e-15) + xi
        ):
            inside = not inside
        j = i
    return inside


def _point_to_segment_distance(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    dx = bx - ax
    dy = by - ay
    len_sq = dx * dx + dy * dy
    if len_sq == 0.0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len_sq))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def point_to_polygon_distance(
    px: float, py: float, polygon: tuple[tuple[float, float], ...]
) -> float:
    """Minimum Euclidean distance from point to polygon (0.0 if inside)."""
    if not polygon:
        return math.inf
    if _point_in_polygon(px, py, polygon):
        return 0.0
    n = len(polygon)
    best = math.inf
    for i in range(n):
        ax, ay = polygon[i]
        bx, by = polygon[(i + 1) % n]
        d = _point_to_segment_distance(px, py, ax, ay, bx, by)
        if d < best:
            best = d
    return best


def compute_draught_score(x: float, y: float, venue: Venue) -> float:
    """Compute monotonic draught score in [0, 1] from distance to draught zones and entrances."""
    min_dist = math.inf
    for zone in venue.zones:
        if zone.type == "draught":
            d = point_to_polygon_distance(x, y, zone.polygon)
            if d < min_dist:
                min_dist = d
    for ent in venue.entrances:
        d = math.hypot(x - ent.x, y - ent.y)
        if d < min_dist:
            min_dist = d
    if math.isinf(min_dist):
        return 0.0
    return float(math.exp(-min_dist / DRAUGHT_DECAY_M))


def compute_heater_score(x: float, y: float, venue: Venue) -> float:
    """Compute monotonic heater score in [0, 1] from distance to heater zones."""
    min_dist = math.inf
    for zone in venue.zones:
        if zone.type == "heater":
            d = point_to_polygon_distance(x, y, zone.polygon)
            if d < min_dist:
                min_dist = d
    if math.isinf(min_dist):
        return 0.0
    return float(math.exp(-min_dist / HEATER_DECAY_M))


def compute_wheelchair_reachability(
    venue: Venue, tables: tuple[Table, ...], clearance_m: float
) -> dict[str, bool]:
    """Compute wheelchair reachability per table via grid BFS after obstacle/table inflation.

    Obstacles and tables are inflated by clearance_m / 2.0 so any passable cell
    centre guarantees a clear corridor of at least clearance_m between edges.
    A table is reachable if any passable cell reachable from an entrance lies
    within (table.radius_m + clearance_m / 2.0 + grid_resolution_m) of the table centre.
    """
    if not venue.entrances:
        return {t.id: False for t in tables}

    res = venue.grid_resolution_m
    nx = max(1, math.ceil(venue.width_m / res))
    ny = max(1, math.ceil(venue.height_m / res))
    half_clear = clearance_m / 2.0

    xs = (np.arange(nx, dtype=np.float64) + 0.5) * res
    ys = (np.arange(ny, dtype=np.float64) + 0.5) * res
    grid_x, grid_y = np.meshgrid(xs, ys)

    blocked = np.zeros((ny, nx), dtype=bool)
    # Keep a half-clearance margin from venue walls
    if half_clear > 0.0:
        blocked |= (
            (grid_x < half_clear)
            | (grid_x > venue.width_m - half_clear)
            | (grid_y < half_clear)
            | (grid_y > venue.height_m - half_clear)
        )

    for obs in venue.obstacles:
        blocked |= (
            (grid_x >= obs.x - half_clear)
            & (grid_x <= obs.x + obs.w + half_clear)
            & (grid_y >= obs.y - half_clear)
            & (grid_y <= obs.y + obs.h + half_clear)
        )

    for t in tables:
        inflated_r = t.radius_m + half_clear
        dist_sq = (grid_x - t.x) ** 2 + (grid_y - t.y) ** 2
        blocked |= dist_sq <= inflated_r * inflated_r

    visited = np.zeros((ny, nx), dtype=bool)
    queue: deque[tuple[int, int]] = deque()

    for ent in venue.entrances:
        ex = min(nx - 1, max(0, int(ent.x / res)))
        ey = min(ny - 1, max(0, int(ent.y / res)))
        # If exact entrance cell is on wall margin, allow small local search for entry cell
        if not blocked[ey, ex]:
            if not visited[ey, ex]:
                visited[ey, ex] = True
                queue.append((ey, ex))
        else:
            search_r = max(1, math.ceil(clearance_m / res) + 1)
            for dy in range(-search_r, search_r + 1):
                for dx in range(-search_r, search_r + 1):
                    cy, cx = ey + dy, ex + dx
                    if (
                        0 <= cy < ny
                        and 0 <= cx < nx
                        and not blocked[cy, cx]
                        and not visited[cy, cx]
                    ):
                        visited[cy, cx] = True
                        queue.append((cy, cx))

    neighbors = ((-1, 0), (1, 0), (0, -1), (0, 1))
    while queue:
        cy, cx = queue.popleft()
        for dy, dx in neighbors:
            ny_i, nx_i = cy + dy, cx + dx
            if (
                0 <= ny_i < ny
                and 0 <= nx_i < nx
                and not blocked[ny_i, nx_i]
                and not visited[ny_i, nx_i]
            ):
                visited[ny_i, nx_i] = True
                queue.append((ny_i, nx_i))

    reach_y, reach_x = np.where(visited)
    if len(reach_x) == 0:
        return {t.id: False for t in tables}

    rx_m = (reach_x.astype(np.float64) + 0.5) * res
    ry_m = (reach_y.astype(np.float64) + 0.5) * res

    reachable: dict[str, bool] = {}
    for t in tables:
        touch_r = t.radius_m + half_clear + res * 1.5
        d_sq = (rx_m - t.x) ** 2 + (ry_m - t.y) ** 2
        reachable[t.id] = bool(np.any(d_sq <= touch_r * touch_r))
    return reachable


def compute_venue_geometry(instance: Instance) -> VenueGeometry:
    """Precompute table draught scores, heater scores, wheelchair reachability, and distances."""
    return compute_geometry(instance.venue, instance.tables, instance.config)


def compute_geometry(venue: Venue, tables: tuple[Table, ...], config: Config) -> VenueGeometry:
    reach_map = compute_wheelchair_reachability(venue, tables, config.wheelchair_clearance_m)
    table_geos: dict[str, TableGeometry] = {}
    for t in tables:
        table_geos[t.id] = TableGeometry(
            table_id=t.id,
            draught_score=compute_draught_score(t.x, t.y, venue),
            heater_score=compute_heater_score(t.x, t.y, venue),
            wheelchair_reachable=reach_map.get(t.id, False),
        )

    distances: dict[tuple[str, str], float] = {}
    for i, ti in enumerate(tables):
        distances[(ti.id, ti.id)] = 0.0
        for j in range(i + 1, len(tables)):
            tj = tables[j]
            d = math.hypot(ti.x - tj.x, ti.y - tj.y)
            distances[(ti.id, tj.id)] = d
            distances[(tj.id, ti.id)] = d

    return VenueGeometry(tables=table_geos, distances=distances)
