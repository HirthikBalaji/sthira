"""Domain model dataclasses and JSON serialization for Sthira."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

AgeBand = Literal["child", "adult", "elder"]
ZoneType = Literal["draught", "heater"]
SideType = Literal["bride", "groom", "both"]


@dataclass(frozen=True)
class Point:
    x: float
    y: float

    def to_dict(self) -> dict[str, float]:
        return {"x": self.x, "y": self.y}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Point:
        return cls(x=float(data["x"]), y=float(data["y"]))


@dataclass(frozen=True)
class Obstacle:
    x: float
    y: float
    w: float
    h: float

    def to_dict(self) -> dict[str, float]:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Obstacle:
        return cls(
            x=float(data["x"]),
            y=float(data["y"]),
            w=float(data["w"]),
            h=float(data["h"]),
        )


@dataclass(frozen=True)
class Zone:
    id: str
    type: ZoneType
    polygon: tuple[tuple[float, float], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "polygon": [[p[0], p[1]] for p in self.polygon],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Zone:
        zone_type = data["type"]
        if zone_type not in ("draught", "heater"):
            raise ValueError(f"Invalid zone type: {zone_type!r}")
        poly = tuple((float(p[0]), float(p[1])) for p in data["polygon"])
        return cls(id=str(data["id"]), type=zone_type, polygon=poly)


@dataclass(frozen=True)
class Venue:
    width_m: float
    height_m: float
    grid_resolution_m: float
    entrances: tuple[Point, ...]
    obstacles: tuple[Obstacle, ...]
    zones: tuple[Zone, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "width_m": self.width_m,
            "height_m": self.height_m,
            "grid_resolution_m": self.grid_resolution_m,
            "entrances": [e.to_dict() for e in self.entrances],
            "obstacles": [o.to_dict() for o in self.obstacles],
            "zones": [z.to_dict() for z in self.zones],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Venue:
        return cls(
            width_m=float(data["width_m"]),
            height_m=float(data["height_m"]),
            grid_resolution_m=float(data["grid_resolution_m"]),
            entrances=tuple(Point.from_dict(e) for e in data.get("entrances", [])),
            obstacles=tuple(Obstacle.from_dict(o) for o in data.get("obstacles", [])),
            zones=tuple(Zone.from_dict(z) for z in data.get("zones", [])),
        )


@dataclass(frozen=True)
class Table:
    id: str
    x: float
    y: float
    capacity: int
    blocked: bool = False
    radius_m: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.id,
            "x": self.x,
            "y": self.y,
            "capacity": self.capacity,
        }
        if self.blocked:
            d["blocked"] = True
        if self.radius_m != 1.0:
            d["radius_m"] = self.radius_m
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Table:
        return cls(
            id=str(data["id"]),
            x=float(data["x"]),
            y=float(data["y"]),
            capacity=int(data["capacity"]),
            blocked=bool(data.get("blocked", False)),
            radius_m=float(data.get("radius_m", 1.0)),
        )


@dataclass(frozen=True)
class Member:
    id: str
    age_band: AgeBand = "adult"
    wheelchair: bool = False
    cold_sensitive: bool = False

    @property
    def seat_equivalent(self) -> int:
        return 2 if self.wheelchair else 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "age_band": self.age_band,
            "wheelchair": self.wheelchair,
            "cold_sensitive": self.cold_sensitive,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Member:
        age = data.get("age_band", "adult")
        if age not in ("child", "adult", "elder"):
            raise ValueError(f"Invalid age_band: {age!r}")
        return cls(
            id=str(data["id"]),
            age_band=age,
            wheelchair=bool(data.get("wheelchair", False)),
            cold_sensitive=bool(data.get("cold_sensitive", False)),
        )


@dataclass(frozen=True)
class Family:
    id: str
    side: SideType
    members: tuple[Member, ...]

    @property
    def guest_count(self) -> int:
        return len(self.members)

    @property
    def seat_demand(self) -> int:
        return sum(m.seat_equivalent for m in self.members)

    @property
    def has_cold_sensitive(self) -> bool:
        return any(m.cold_sensitive for m in self.members)

    @property
    def has_wheelchair(self) -> bool:
        return any(m.wheelchair for m in self.members)

    @property
    def has_elder(self) -> bool:
        return any(m.age_band == "elder" for m in self.members)

    def move_cost(self, elder_weight: int = 2, wheelchair_weight: int = 3) -> int:
        """Integer move penalty when this family changes tables."""
        total = 0
        for m in self.members:
            w = 1
            if m.wheelchair:
                w = max(w, wheelchair_weight)
            elif m.age_band == "elder":
                w = max(w, elder_weight)
            total += w
        return total

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "side": self.side,
            "members": [m.to_dict() for m in self.members],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Family:
        side = data.get("side", "both")
        if side not in ("bride", "groom", "both"):
            raise ValueError(f"Invalid side: {side!r}")
        return cls(
            id=str(data["id"]),
            side=side,
            members=tuple(Member.from_dict(m) for m in data["members"]),
        )


@dataclass(frozen=True)
class PairConstraint:
    a: str
    b: str
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"a": self.a, "b": self.b}
        if self.reason:
            d["reason"] = self.reason
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PairConstraint:
        return cls(
            a=str(data["a"]),
            b=str(data["b"]),
            reason=str(data.get("reason", "")),
        )


@dataclass(frozen=True)
class FixedConstraint:
    family: str
    table: str

    def to_dict(self) -> dict[str, str]:
        return {"family": self.family, "table": self.table}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FixedConstraint:
        return cls(family=str(data["family"]), table=str(data["table"]))


@dataclass(frozen=True)
class AffinityEdge:
    a: str
    b: str
    w: int

    def to_dict(self) -> dict[str, Any]:
        return {"a": self.a, "b": self.b, "w": self.w}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AffinityEdge:
        return cls(a=str(data["a"]), b=str(data["b"]), w=int(data["w"]))


@dataclass(frozen=True)
class Constraints:
    must_separate: tuple[PairConstraint, ...] = ()
    must_together: tuple[PairConstraint, ...] = ()
    fixed: tuple[FixedConstraint, ...] = ()
    affinity: tuple[AffinityEdge, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "must_separate": [c.to_dict() for c in self.must_separate],
            "must_together": [c.to_dict() for c in self.must_together],
            "fixed": [c.to_dict() for c in self.fixed],
            "affinity": [c.to_dict() for c in self.affinity],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Constraints:
        return cls(
            must_separate=tuple(
                PairConstraint.from_dict(c) for c in data.get("must_separate", [])
            ),
            must_together=tuple(
                PairConstraint.from_dict(c) for c in data.get("must_together", [])
            ),
            fixed=tuple(FixedConstraint.from_dict(c) for c in data.get("fixed", [])),
            affinity=tuple(AffinityEdge.from_dict(c) for c in data.get("affinity", [])),
        )


@dataclass(frozen=True)
class Config:
    min_separation_m: float = 6.0
    draught_threshold: float = 0.3
    wheelchair_clearance_m: float = 1.2
    must_together_hard: bool = True
    side_mixing_weight: float = 0.0
    heater_bonus_weight: float = 2.0
    imbalance_penalty_weight: float = 0.2

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_separation_m": self.min_separation_m,
            "draught_threshold": self.draught_threshold,
            "wheelchair_clearance_m": self.wheelchair_clearance_m,
            "must_together_hard": self.must_together_hard,
            "side_mixing_weight": self.side_mixing_weight,
            "heater_bonus_weight": self.heater_bonus_weight,
            "imbalance_penalty_weight": self.imbalance_penalty_weight,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Config:
        return cls(
            min_separation_m=float(data.get("min_separation_m", 6.0)),
            draught_threshold=float(data.get("draught_threshold", 0.3)),
            wheelchair_clearance_m=float(data.get("wheelchair_clearance_m", 1.2)),
            must_together_hard=bool(data.get("must_together_hard", True)),
            side_mixing_weight=float(data.get("side_mixing_weight", 0.0)),
            heater_bonus_weight=float(data.get("heater_bonus_weight", 2.0)),
            imbalance_penalty_weight=float(data.get("imbalance_penalty_weight", 0.2)),
        )


@dataclass(frozen=True)
class Instance:
    venue: Venue
    tables: tuple[Table, ...]
    families: tuple[Family, ...]
    constraints: Constraints = field(default_factory=Constraints)
    config: Config = field(default_factory=Config)
    schema_version: int = 1
    seed: int | None = None

    def table_map(self) -> dict[str, Table]:
        return {t.id: t for t in self.tables}

    def family_map(self) -> dict[str, Family]:
        return {f.id: f for f in self.families}

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "schema_version": self.schema_version,
            "venue": self.venue.to_dict(),
            "tables": [t.to_dict() for t in self.tables],
            "families": [f.to_dict() for f in self.families],
            "constraints": self.constraints.to_dict(),
            "config": self.config.to_dict(),
        }
        if self.seed is not None:
            d["seed"] = self.seed
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Instance:
        version = int(data.get("schema_version", 1))
        if version != 1:
            raise ValueError(f"Unsupported schema_version: {version}")
        seed_val = data.get("seed")
        return cls(
            schema_version=version,
            venue=Venue.from_dict(data["venue"]),
            tables=tuple(Table.from_dict(t) for t in data["tables"]),
            families=tuple(Family.from_dict(f) for f in data["families"]),
            constraints=Constraints.from_dict(data.get("constraints", {})),
            config=Config.from_dict(data.get("config", {})),
            seed=int(seed_val) if seed_val is not None else None,
        )


@dataclass(frozen=True)
class Plan:
    assignments: dict[str, str]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "assignments": dict(self.assignments),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Plan:
        return cls(
            assignments={str(k): str(v) for k, v in data["assignments"].items()},
            metadata=dict(data.get("metadata", {})),
        )
