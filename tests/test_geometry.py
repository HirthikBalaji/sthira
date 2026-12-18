"""Unit tests for floor plan geometry (draught, heater, wheelchair reachability)."""

from solver.geometry import (
    compute_draught_score,
    compute_heater_score,
    compute_wheelchair_reachability,
)
from solver.model import Obstacle, Point, Table, Venue, Zone


def test_draught_and_heater_scores_monotonic() -> None:
    venue = Venue(
        width_m=30.0,
        height_m=20.0,
        grid_resolution_m=0.5,
        entrances=(Point(1.0, 10.0),),
        obstacles=(),
        zones=(
            Zone(
                id="Z_D",
                type="draught",
                polygon=((0.0, 5.0), (3.0, 5.0), (3.0, 15.0), (0.0, 15.0)),
            ),
            Zone(
                id="Z_H",
                type="heater",
                polygon=((25.0, 5.0), (29.0, 5.0), (29.0, 15.0), (25.0, 15.0)),
            ),
        ),
    )

    d_near = compute_draught_score(4.0, 10.0, venue)
    d_mid = compute_draught_score(10.0, 10.0, venue)
    d_far = compute_draught_score(25.0, 10.0, venue)
    assert 0.0 <= d_far < d_mid < d_near <= 1.0

    h_near = compute_heater_score(26.0, 10.0, venue)
    h_mid = compute_heater_score(18.0, 10.0, venue)
    h_far = compute_heater_score(4.0, 10.0, venue)
    assert 0.0 <= h_far < h_mid < h_near <= 1.0


def test_wheelchair_reachability_blocked_vs_open_corridor() -> None:
    # A vertical wall at x=10 with a 0.8m gap (too narrow for 1.2m wheelchair)
    narrow_venue = Venue(
        width_m=24.0,
        height_m=16.0,
        grid_resolution_m=0.5,
        entrances=(Point(1.0, 8.0),),
        obstacles=(
            Obstacle(x=10.0, y=0.0, w=1.0, h=7.6),
            Obstacle(x=10.0, y=8.4, w=1.0, h=7.6),
        ),
        zones=(),
    )
    tables = (
        Table(id="T_FRONT", x=5.0, y=8.0, capacity=10),
        Table(id="T_BACK", x=18.0, y=8.0, capacity=10),
    )
    reach_narrow = compute_wheelchair_reachability(narrow_venue, tables, clearance_m=1.2)
    assert reach_narrow["T_FRONT"] is True
    assert reach_narrow["T_BACK"] is False

    # Widen gap to 3.0m (y=6.5 to y=9.5): now T_BACK is reachable
    wide_venue = Venue(
        width_m=24.0,
        height_m=16.0,
        grid_resolution_m=0.5,
        entrances=(Point(1.0, 8.0),),
        obstacles=(
            Obstacle(x=10.0, y=0.0, w=1.0, h=6.5),
            Obstacle(x=10.0, y=9.5, w=1.0, h=6.5),
        ),
        zones=(),
    )
    reach_wide = compute_wheelchair_reachability(wide_venue, tables, clearance_m=1.2)
    assert reach_wide["T_FRONT"] is True
    assert reach_wide["T_BACK"] is True


def test_wheelchair_reachability_three_scenarios() -> None:
    # (a) Table in open floor is accessible
    open_venue = Venue(
        width_m=20.0,
        height_m=16.0,
        grid_resolution_m=0.5,
        entrances=(Point(1.0, 8.0),),
        obstacles=(),
        zones=(),
    )
    t_open = (Table(id="T_OPEN", x=10.0, y=8.0, capacity=10),)
    assert compute_wheelchair_reachability(open_venue, t_open, clearance_m=1.2)["T_OPEN"] is True

    # (b) Table behind a <1.2m gap in a wall is not accessible
    narrow_gap_venue = Venue(
        width_m=20.0,
        height_m=16.0,
        grid_resolution_m=0.5,
        entrances=(Point(1.0, 8.0),),
        obstacles=(
            Obstacle(x=9.0, y=0.0, w=1.0, h=7.5),
            Obstacle(x=9.0, y=8.5, w=1.0, h=7.5),  # 1.0m gap < 1.2m
        ),
        zones=(),
    )
    t_behind = (Table(id="T_BEHIND", x=15.0, y=8.0, capacity=10),)
    assert (
        compute_wheelchair_reachability(narrow_gap_venue, t_behind, clearance_m=1.2)["T_BEHIND"]
        is False
    )

    # (c) Table behind/between two tables spaced <1.2m apart against walls is not accessible
    # Corridor at y in [0, 16] has two tables at x=10, y=5.5 and y=10.5 (edge gap = 3.0m)
    # vs two tables blocking a 7m alcove with edge gap = 1.0m (< 1.2m):
    alcove_venue = Venue(
        width_m=20.0,
        height_m=16.0,
        grid_resolution_m=0.5,
        entrances=(Point(1.0, 8.0),),
        obstacles=(
            Obstacle(x=10.0, y=0.0, w=10.0, h=4.5),
            Obstacle(x=10.0, y=11.5, w=10.0, h=4.5),
        ),
        zones=(),
    )
    # Two tables of radius 1.0m at x=10.5, y=6.5 and y=9.5 -> edge-to-edge gap = 1.0m < 1.2m
    # Gap between table edge and wall (y=4.5, y=11.5) is 6.5-1.0-4.5 = 1.0m < 1.2m
    alcove_tables = (
        Table(id="T_LEFT_1", x=10.5, y=6.5, capacity=10, radius_m=1.0),
        Table(id="T_LEFT_2", x=10.5, y=9.5, capacity=10, radius_m=1.0),
        Table(id="T_PINCHED", x=15.0, y=8.0, capacity=10, radius_m=1.0),
    )
    reach_alcove = compute_wheelchair_reachability(alcove_venue, alcove_tables, clearance_m=1.2)
    assert reach_alcove["T_LEFT_1"] is True
    assert reach_alcove["T_LEFT_2"] is True
    assert reach_alcove["T_PINCHED"] is False
