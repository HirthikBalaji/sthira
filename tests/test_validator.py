"""Unit tests ensuring the independent validator catches every hard violation H1-H8."""

from solver.model import (
    Config,
    Constraints,
    Family,
    FixedConstraint,
    Instance,
    Member,
    Obstacle,
    PairConstraint,
    Plan,
    Point,
    Table,
    Venue,
    Zone,
)
from solver.validator import validate_plan


def _base_instance() -> Instance:
    venue = Venue(
        width_m=30.0,
        height_m=20.0,
        grid_resolution_m=0.5,
        entrances=(Point(1.0, 10.0),),
        obstacles=(
            # Wall blocking T_UNREACHABLE on the far right
            Obstacle(x=22.0, y=0.0, w=1.0, h=20.0),
        ),
        zones=(
            Zone(
                id="Z_DRAUGHT",
                type="draught",
                polygon=((0.0, 6.0), (4.0, 6.0), (4.0, 14.0), (0.0, 14.0)),
            ),
        ),
    )
    tables = (
        Table(id="T_DRAUGHT", x=3.0, y=10.0, capacity=8),
        Table(id="T_SAFE_A", x=12.0, y=5.0, capacity=8),
        Table(id="T_SAFE_B", x=12.0, y=15.0, capacity=8),
        Table(id="T_CLOSE", x=15.0, y=5.0, capacity=8),  # 3.0m from T_SAFE_A (< 6.0m)
        Table(id="T_BLOCKED", x=18.0, y=15.0, capacity=8, blocked=True),
        Table(id="T_UNREACH", x=26.0, y=10.0, capacity=8),
    )
    families = (
        Family(
            id="F_COLD",
            side="bride",
            members=(
                Member(id="G1", age_band="elder", cold_sensitive=True),
                Member(id="G2", age_band="adult"),
            ),
        ),
        Family(
            id="F_WC",
            side="groom",
            members=(
                Member(id="G3", age_band="adult", wheelchair=True),  # 2 seats
                Member(id="G4", age_band="adult"),
            ),
        ),
        Family(
            id="F_BIG",
            side="bride",
            members=tuple(Member(id=f"GB{i}") for i in range(6)),
        ),
        Family(
            id="F_PIN",
            side="groom",
            members=(Member(id="G11"), Member(id="G12")),
        ),
    )
    constraints = Constraints(
        must_separate=(PairConstraint(a="F_COLD", b="F_PIN", reason="dispute"),),
        must_together=(PairConstraint(a="F_COLD", b="F_WC", reason="care"),),
        fixed=(FixedConstraint(family="F_PIN", table="T_SAFE_B"),),
    )
    return Instance(
        venue=venue,
        tables=tables,
        families=families,
        constraints=constraints,
        config=Config(min_separation_m=6.0, draught_threshold=0.3, wheelchair_clearance_m=1.2),
    )


def test_valid_plan_has_zero_violations() -> None:
    inst = _base_instance()
    plan = Plan(
        assignments={
            "F_COLD": "T_SAFE_A",
            "F_WC": "T_SAFE_A",  # 2 + 3 = 5 <= 8
            "F_BIG": "T_CLOSE",
            "F_PIN": "T_SAFE_B",
        }
    )
    assert validate_plan(inst, plan) == []


def test_h1_unassigned_unknown_family_and_table() -> None:
    inst = _base_instance()
    plan = Plan(assignments={"F_COLD": "T_SAFE_A", "F_WC": "NO_TABLE", "F_EXTRA": "T_SAFE_A"})
    codes = {v.code for v in validate_plan(inst, plan)}
    assert "H1_UNASSIGNED" in codes
    assert "H1_UNKNOWN_TABLE" in codes
    assert "H1_UNKNOWN_FAMILY" in codes


def test_h2_capacity_with_wheelchair_two_seats() -> None:
    inst = _base_instance()
    # F_BIG (6) + F_WC (2 + 1 = 3) = 9 > 8
    plan = Plan(
        assignments={
            "F_COLD": "T_CLOSE",
            "F_WC": "T_CLOSE",
            "F_BIG": "T_CLOSE",
            "F_PIN": "T_SAFE_B",
        }
    )
    codes = {v.code for v in validate_plan(inst, plan)}
    assert "H2_CAPACITY" in codes


def test_h3_cold_sensitive_in_draught() -> None:
    inst = _base_instance()
    plan = Plan(
        assignments={
            "F_COLD": "T_DRAUGHT",
            "F_WC": "T_DRAUGHT",
            "F_BIG": "T_CLOSE",
            "F_PIN": "T_SAFE_B",
        }
    )
    codes = {v.code for v in validate_plan(inst, plan)}
    assert "H3_DRAUGHT" in codes


def test_h4_wheelchair_at_unreachable_table() -> None:
    inst = _base_instance()
    plan = Plan(
        assignments={
            "F_COLD": "T_UNREACH",
            "F_WC": "T_UNREACH",
            "F_BIG": "T_CLOSE",
            "F_PIN": "T_SAFE_B",
        }
    )
    codes = {v.code for v in validate_plan(inst, plan)}
    assert "H4_WHEELCHAIR" in codes


def test_h5_must_separate_too_close_and_same_table() -> None:
    inst = _base_instance()
    # T_SAFE_A (12,5) and T_CLOSE (15,5) are 3m apart (< 6m)
    inst_close = Instance(
        venue=inst.venue,
        tables=inst.tables,
        families=inst.families,
        constraints=Constraints(
            must_separate=(PairConstraint(a="F_COLD", b="F_BIG"),),
        ),
        config=inst.config,
    )
    plan_close = Plan(
        assignments={
            "F_COLD": "T_SAFE_A",
            "F_WC": "T_SAFE_A",
            "F_BIG": "T_CLOSE",
            "F_PIN": "T_SAFE_B",
        }
    )
    assert any(v.code == "H5_MUST_SEPARATE" for v in validate_plan(inst_close, plan_close))

    plan_same = Plan(
        assignments={
            "F_COLD": "T_SAFE_A",
            "F_WC": "T_SAFE_A",
            "F_BIG": "T_SAFE_A",
            "F_PIN": "T_SAFE_B",
        }
    )
    assert any(v.code == "H5_MUST_SEPARATE" for v in validate_plan(inst_close, plan_same))


def test_h6_must_together_violated() -> None:
    inst = _base_instance()
    plan = Plan(
        assignments={
            "F_COLD": "T_SAFE_A",
            "F_WC": "T_CLOSE",
            "F_BIG": "T_SAFE_A",
            "F_PIN": "T_SAFE_B",
        }
    )
    assert any(v.code == "H6_MUST_TOGETHER" for v in validate_plan(inst, plan))


def test_h7_fixed_violated() -> None:
    inst = _base_instance()
    plan = Plan(
        assignments={
            "F_COLD": "T_SAFE_A",
            "F_WC": "T_SAFE_A",
            "F_BIG": "T_CLOSE",
            "F_PIN": "T_CLOSE",
        }
    )
    assert any(v.code == "H7_FIXED" for v in validate_plan(inst, plan))


def test_h8_blocked_table_occupied() -> None:
    inst = _base_instance()
    plan = Plan(
        assignments={
            "F_COLD": "T_SAFE_A",
            "F_WC": "T_SAFE_A",
            "F_BIG": "T_BLOCKED",
            "F_PIN": "T_SAFE_B",
        }
    )
    assert any(v.code == "H8_BLOCKED_TABLE" for v in validate_plan(inst, plan))
