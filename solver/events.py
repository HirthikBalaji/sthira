"""Change event types, application logic, and seeded event generator."""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from typing import Any, Literal

from solver.model import (
    AgeBand,
    Constraints,
    Family,
    FixedConstraint,
    Instance,
    Member,
    PairConstraint,
    SideType,
    Zone,
    ZoneType,
)

EventKind = Literal[
    "ADD_FAMILY",
    "REMOVE_FAMILY",
    "RESIZE_FAMILY",
    "ADD_CONSTRAINT",
    "BLOCK_TABLE",
    "CHANGE_ZONE",
]


@dataclass(frozen=True)
class AddFamilyEvent:
    family: Family
    kind: Literal["ADD_FAMILY"] = "ADD_FAMILY"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "family": self.family.to_dict()}


@dataclass(frozen=True)
class RemoveFamilyEvent:
    family_id: str
    kind: Literal["REMOVE_FAMILY"] = "REMOVE_FAMILY"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "family_id": self.family_id}


@dataclass(frozen=True)
class ResizeFamilyEvent:
    family_id: str
    new_members: tuple[Member, ...]
    kind: Literal["RESIZE_FAMILY"] = "RESIZE_FAMILY"

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "family_id": self.family_id,
            "new_members": [m.to_dict() for m in self.new_members],
        }


@dataclass(frozen=True)
class AddConstraintEvent:
    constraint_type: Literal["separate", "together", "fixed"]
    a: str
    b: str = ""
    table_id: str = ""
    reason: str = ""
    kind: Literal["ADD_CONSTRAINT"] = "ADD_CONSTRAINT"

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "constraint_type": self.constraint_type,
            "a": self.a,
            "b": self.b,
            "table_id": self.table_id,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class BlockTableEvent:
    table_id: str
    kind: Literal["BLOCK_TABLE"] = "BLOCK_TABLE"

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "table_id": self.table_id}


@dataclass(frozen=True)
class ChangeZoneEvent:
    zone_id: str
    disabled: bool = False
    new_type: ZoneType | None = None
    kind: Literal["CHANGE_ZONE"] = "CHANGE_ZONE"

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "zone_id": self.zone_id,
            "disabled": self.disabled,
            "new_type": self.new_type,
        }


Event = (
    AddFamilyEvent
    | RemoveFamilyEvent
    | ResizeFamilyEvent
    | AddConstraintEvent
    | BlockTableEvent
    | ChangeZoneEvent
)


def event_from_dict(data: dict[str, Any]) -> Event:
    kind = data["kind"]
    if kind == "ADD_FAMILY":
        return AddFamilyEvent(family=Family.from_dict(data["family"]))
    if kind == "REMOVE_FAMILY":
        return RemoveFamilyEvent(family_id=str(data["family_id"]))
    if kind == "RESIZE_FAMILY":
        return ResizeFamilyEvent(
            family_id=str(data["family_id"]),
            new_members=tuple(Member.from_dict(m) for m in data["new_members"]),
        )
    if kind == "ADD_CONSTRAINT":
        ctype = data["constraint_type"]
        if ctype not in ("separate", "together", "fixed"):
            raise ValueError(f"Invalid constraint_type: {ctype!r}")
        return AddConstraintEvent(
            constraint_type=ctype,
            a=str(data["a"]),
            b=str(data.get("b", "")),
            table_id=str(data.get("table_id", "")),
            reason=str(data.get("reason", "")),
        )
    if kind == "BLOCK_TABLE":
        return BlockTableEvent(table_id=str(data["table_id"]))
    if kind == "CHANGE_ZONE":
        nt = data.get("new_type")
        if nt is not None and nt not in ("draught", "heater"):
            raise ValueError(f"Invalid new_type: {nt!r}")
        return ChangeZoneEvent(
            zone_id=str(data["zone_id"]),
            disabled=bool(data.get("disabled", False)),
            new_type=nt,
        )
    raise ValueError(f"Unknown event kind: {kind!r}")


def apply_event(instance: Instance, event: Event) -> Instance:
    """Return a new Instance with the change event applied."""
    if isinstance(event, AddFamilyEvent):
        if any(f.id == event.family.id for f in instance.families):
            raise ValueError(f"Family {event.family.id} already exists")
        return replace(instance, families=instance.families + (event.family,))

    if isinstance(event, RemoveFamilyEvent):
        fid = event.family_id
        new_fams = tuple(f for f in instance.families if f.id != fid)
        c = instance.constraints
        new_c = Constraints(
            must_separate=tuple(p for p in c.must_separate if p.a != fid and p.b != fid),
            must_together=tuple(p for p in c.must_together if p.a != fid and p.b != fid),
            fixed=tuple(x for x in c.fixed if x.family != fid),
            affinity=tuple(e for e in c.affinity if e.a != fid and e.b != fid),
        )
        return replace(instance, families=new_fams, constraints=new_c)

    if isinstance(event, ResizeFamilyEvent):
        found = False
        new_fams_list: list[Family] = []
        for f in instance.families:
            if f.id == event.family_id:
                new_fams_list.append(replace(f, members=event.new_members))
                found = True
            else:
                new_fams_list.append(f)
        if not found:
            raise ValueError(f"Family {event.family_id} not found")
        return replace(instance, families=tuple(new_fams_list))

    if isinstance(event, AddConstraintEvent):
        c = instance.constraints
        if event.constraint_type == "separate":
            new_c = replace(
                c,
                must_separate=c.must_separate
                + (PairConstraint(a=event.a, b=event.b, reason=event.reason),),
            )
        elif event.constraint_type == "together":
            new_c = replace(
                c,
                must_together=c.must_together
                + (PairConstraint(a=event.a, b=event.b, reason=event.reason),),
            )
        else:
            # Replace existing pin for same family if present
            kept = tuple(x for x in c.fixed if x.family != event.a)
            new_c = replace(
                c,
                fixed=kept + (FixedConstraint(family=event.a, table=event.table_id),),
            )
        return replace(instance, constraints=new_c)

    if isinstance(event, BlockTableEvent):
        found = False
        new_tables = []
        for t in instance.tables:
            if t.id == event.table_id:
                new_tables.append(replace(t, blocked=True))
                found = True
            else:
                new_tables.append(t)
        if not found:
            raise ValueError(f"Table {event.table_id} not found")
        return replace(instance, tables=tuple(new_tables))

    if isinstance(event, ChangeZoneEvent):
        new_zones: list[Zone] = []
        for z in instance.venue.zones:
            if z.id == event.zone_id:
                if event.disabled:
                    continue
                if event.new_type is not None:
                    new_zones.append(replace(z, type=event.new_type))
                else:
                    new_zones.append(z)
            else:
                new_zones.append(z)
        new_venue = replace(instance.venue, zones=tuple(new_zones))
        return replace(instance, venue=new_venue)

    raise TypeError(f"Unsupported event: {event!r}")


@dataclass(frozen=True)
class GeneratedEvent:
    event: Event
    expected_feasible: bool
    description: str


def generate_event_sequence(
    instance: Instance,
    seed: int,
    n_events: int = 5,
    include_infeasible: bool = False,
) -> list[GeneratedEvent]:
    """Generate a seeded sequence of synthetic wedding RSVP/venue events."""
    rng = random.Random(seed)
    curr = instance
    events: list[GeneratedEvent] = []
    next_fam_idx = len(curr.families) + 100
    next_guest_idx = sum(f.guest_count for f in curr.families) + 1000

    for step in range(n_events):
        if include_infeasible and step == n_events - 1 and len(curr.families) >= 2:
            # Deliberate infeasible event: oversized family exceeding max table capacity
            max_cap = max((t.capacity for t in curr.tables if not t.blocked), default=10)
            over_size = max_cap + 4
            members = tuple(
                Member(id=f"G_INF_{step}_{i}", age_band="adult") for i in range(over_size)
            )
            ev: Event = AddFamilyEvent(
                family=Family(id=f"F_INF_{step}", side="bride", members=members)
            )
            events.append(
                GeneratedEvent(
                    event=ev,
                    expected_feasible=False,
                    description=f"Oversized late RSVP ({over_size} > max cap {max_cap})",
                )
            )
            curr = apply_event(curr, ev)
            continue

        choice = rng.choices(
            [
                "ADD_FAMILY",
                "REMOVE_FAMILY",
                "RESIZE_FAMILY",
                "ADD_CONSTRAINT",
                "BLOCK_TABLE",
                "CHANGE_ZONE",
            ],
            weights=[0.30, 0.20, 0.20, 0.15, 0.10, 0.05],
            k=1,
        )[0]

        pinned_fams = {x.family for x in curr.constraints.fixed}
        pinned_tables = {x.table for x in curr.constraints.fixed}

        if choice == "ADD_FAMILY":
            size = rng.randint(2, 6)
            side: SideType = rng.choice(["bride", "groom"])
            has_cold = rng.random() < 0.2
            members_list: list[Member] = []
            for m_i in range(size):
                age: AgeBand = "elder" if (has_cold and m_i == 0) else "adult"
                members_list.append(
                    Member(
                        id=f"G{next_guest_idx}",
                        age_band=age,
                        wheelchair=False,
                        cold_sensitive=(has_cold and m_i == 0),
                    )
                )
                next_guest_idx += 1
            fam = Family(id=f"F{next_fam_idx}", side=side, members=tuple(members_list))
            next_fam_idx += 1
            ev = AddFamilyEvent(family=fam)
            desc = f"Late RSVP: {fam.id} ({size} guests)"

        elif choice == "REMOVE_FAMILY" and len(curr.families) > 5:
            candidates = [f for f in curr.families if f.id not in pinned_fams]
            victim = rng.choice(candidates if candidates else list(curr.families))
            ev = RemoveFamilyEvent(family_id=victim.id)
            desc = f"Dropout: {victim.id} ({victim.guest_count} guests)"

        elif choice == "RESIZE_FAMILY" and curr.families:
            target_fam = rng.choice(curr.families)
            if target_fam.guest_count >= 3 and rng.random() < 0.4:
                new_m = target_fam.members[:-1]
                desc = f"Resize {target_fam.id}: {target_fam.guest_count} -> {len(new_m)}"
            else:
                new_m = target_fam.members + (Member(id=f"G{next_guest_idx}", age_band="adult"),)
                next_guest_idx += 1
                desc = f"Resize {target_fam.id}: {target_fam.guest_count} -> {len(new_m)}"
            ev = ResizeFamilyEvent(family_id=target_fam.id, new_members=new_m)

        elif choice == "ADD_CONSTRAINT" and len(curr.families) >= 4:
            pool = [f for f in curr.families if f.id not in pinned_fams]
            if len(pool) >= 2:
                fa, fb = rng.sample(pool, k=2)
                ev = AddConstraintEvent(
                    constraint_type="separate",
                    a=fa.id,
                    b=fb.id,
                    reason="late seating conflict",
                )
                desc = f"Separate {fa.id} and {fb.id}"
            else:
                ev = ChangeZoneEvent(zone_id="Z_HEATER_STAGE", disabled=True)
                desc = "Heater zone disabled"

        elif choice == "BLOCK_TABLE":
            avail = [t for t in curr.tables if not t.blocked and t.id not in pinned_tables]
            if avail and sum(t.capacity for t in avail) - 12 > sum(
                f.seat_demand for f in curr.families
            ):
                vt = rng.choice(avail)
                ev = BlockTableEvent(table_id=vt.id)
                desc = f"Block table {vt.id}"
            else:
                ev = ChangeZoneEvent(zone_id="Z_HEATER_STAGE", disabled=True)
                desc = "Heater zone disabled"

        else:
            ev = ChangeZoneEvent(zone_id="Z_HEATER_STAGE", disabled=True)
            desc = "Heater zone disabled"

        events.append(GeneratedEvent(event=ev, expected_feasible=True, description=desc))
        curr = apply_event(curr, ev)

    return events
