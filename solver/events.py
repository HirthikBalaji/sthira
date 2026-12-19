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
    Plan,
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
    add_polygon: tuple[tuple[float, float], ...] | None = None
    kind: Literal["CHANGE_ZONE"] = "CHANGE_ZONE"

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "kind": self.kind,
            "zone_id": self.zone_id,
            "disabled": self.disabled,
            "new_type": self.new_type,
        }
        if self.add_polygon is not None:
            d["add_polygon"] = [[p[0], p[1]] for p in self.add_polygon]
        return d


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
        raw_poly = data.get("add_polygon")
        add_poly = (
            tuple((float(p[0]), float(p[1])) for p in raw_poly)
            if raw_poly is not None
            else None
        )
        return ChangeZoneEvent(
            zone_id=str(data["zone_id"]),
            disabled=bool(data.get("disabled", False)),
            new_type=nt,
            add_polygon=add_poly,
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
        if event.add_polygon is not None:
            z_type: ZoneType = event.new_type if event.new_type is not None else "draught"
            new_z = Zone(id=event.zone_id, type=z_type, polygon=event.add_polygon)
            kept_zones = tuple(z for z in instance.venue.zones if z.id != event.zone_id)
            return replace(instance, venue=replace(instance.venue, zones=kept_zones + (new_z,)))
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
    """Generated event with the generator's heuristic feasibility guess (not solver-verified)."""

    event: Event
    generator_expected_feasible: bool
    description: str


def generate_event_sequence(
    instance: Instance,
    seed: int,
    n_events: int = 5,
    include_infeasible: bool = False,
    profile: Literal["normal", "tight"] = "normal",
    prev_plan: Plan | None = None,
) -> list[GeneratedEvent]:
    """Generate a seeded sequence of synthetic wedding RSVP/venue events."""
    rng = random.Random(seed)
    curr = instance
    events: list[GeneratedEvent] = []
    existing_fids = {f.id for f in curr.families}
    existing_gids = {m.id for f in curr.families for m in f.members}
    next_fam_idx = len(curr.families) + 100
    while f"F{next_fam_idx}" in existing_fids:
        next_fam_idx += 1
    next_guest_idx = sum(f.guest_count for f in curr.families) + 1000
    while f"G{next_guest_idx}" in existing_gids:
        next_guest_idx += 1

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
                    generator_expected_feasible=False,
                    description=f"Oversized late RSVP ({over_size} > max cap {max_cap})",
                )
            )
            curr = apply_event(curr, ev)
            continue

        if profile == "tight":
            choice = rng.choices(
                [
                    "ADD_FAMILY",
                    "RESIZE_FAMILY",
                    "ADD_CONSTRAINT",
                    "BLOCK_TABLE",
                    "CHANGE_ZONE",
                ],
                weights=[0.25, 0.25, 0.20, 0.15, 0.15],
                k=1,
            )[0]
        else:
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
        total_cap = sum(t.capacity for t in curr.tables if not t.blocked)
        total_dem = sum(f.seat_demand for f in curr.families)
        spare_seats = total_cap - total_dem

        if choice == "ADD_FAMILY" and spare_seats >= 3:
            size = rng.randint(2, min(6, spare_seats))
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
            if profile == "tight" and spare_seats >= 2:
                # Resize UP by +1 or +2 members
                up_pool = [f for f in curr.families if f.seat_demand <= 8]
                target_fam = rng.choice(up_pool if up_pool else list(curr.families))
                add_n = min(2, spare_seats)
                extra = tuple(
                    Member(id=f"G{next_guest_idx + i}", age_band="adult") for i in range(add_n)
                )
                next_guest_idx += add_n
                new_m = target_fam.members + extra
                desc = f"Resize up {target_fam.id}: {target_fam.guest_count} -> {len(new_m)}"
            else:
                target_fam = rng.choice(curr.families)
                if target_fam.guest_count >= 3 and rng.random() < 0.4:
                    new_m = target_fam.members[:-1]
                    desc = f"Resize {target_fam.id}: {target_fam.guest_count} -> {len(new_m)}"
                else:
                    new_m = target_fam.members + (
                        Member(id=f"G{next_guest_idx}", age_band="adult"),
                    )
                    next_guest_idx += 1
                    desc = f"Resize {target_fam.id}: {target_fam.guest_count} -> {len(new_m)}"
            ev = ResizeFamilyEvent(family_id=target_fam.id, new_members=new_m)

        elif choice == "ADD_CONSTRAINT" and len(curr.families) >= 4:
            if profile == "tight" and prev_plan is not None:
                # Separate two families currently at the SAME table
                by_t: dict[str, list[str]] = {}
                for f in curr.families:
                    if f.id not in pinned_fams and f.id in prev_plan.assignments:
                        by_t.setdefault(prev_plan.assignments[f.id], []).append(f.id)
                same_table_pairs = [
                    (fids[0], fids[1]) for fids in by_t.values() if len(fids) >= 2
                ]
                if same_table_pairs:
                    fa_id, fb_id = rng.choice(same_table_pairs)
                    ev = AddConstraintEvent(
                        constraint_type="separate",
                        a=fa_id,
                        b=fb_id,
                        reason="same-table late conflict",
                    )
                    desc = f"Separate same-table pair {fa_id} and {fb_id}"
                else:
                    pool = [f for f in curr.families if f.id not in pinned_fams]
                    fa, fb = rng.sample(pool, k=2)
                    ev = AddConstraintEvent(
                        constraint_type="separate", a=fa.id, b=fb.id, reason="late conflict"
                    )
                    desc = f"Separate {fa.id} and {fb.id}"
            else:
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
            if profile == "tight" and prev_plan is not None:
                seated_tids = set(prev_plan.assignments.values())
                avail_seated = [
                    t for t in avail if t.id in seated_tids and spare_seats >= t.capacity
                ]
                if avail_seated:
                    vt = rng.choice(avail_seated)
                    ev = BlockTableEvent(table_id=vt.id)
                    desc = f"Block occupied table {vt.id}"
                elif avail and spare_seats >= max(t.capacity for t in avail):
                    vt = rng.choice(avail)
                    ev = BlockTableEvent(table_id=vt.id)
                    desc = f"Block table {vt.id}"
                else:
                    ev = ChangeZoneEvent(zone_id="Z_HEATER_STAGE", disabled=True)
                    desc = "Heater zone disabled"
            elif avail and spare_seats > 12:
                vt = rng.choice(avail)
                ev = BlockTableEvent(table_id=vt.id)
                desc = f"Block table {vt.id}"
            else:
                ev = ChangeZoneEvent(zone_id="Z_HEATER_STAGE", disabled=True)
                desc = "Heater zone disabled"

        else:
            if profile == "tight" and prev_plan is not None:
                cold_fams = [
                    f
                    for f in curr.families
                    if f.has_cold_sensitive and f.id in prev_plan.assignments
                ]
                tmap = curr.table_map()
                if cold_fams:
                    cf = rng.choice(cold_fams)
                    ct = tmap[prev_plan.assignments[cf.id]]
                    poly = (
                        (ct.x - 1.5, ct.y - 1.5),
                        (ct.x + 1.5, ct.y - 1.5),
                        (ct.x + 1.5, ct.y + 1.5),
                        (ct.x - 1.5, ct.y + 1.5),
                    )
                    ev = ChangeZoneEvent(
                        zone_id=f"Z_NEW_DRAUGHT_{step}",
                        new_type="draught",
                        add_polygon=poly,
                    )
                    desc = f"New draught near {ct.id} (invalidates {cf.id})"
                else:
                    ev = ChangeZoneEvent(zone_id="Z_HEATER_STAGE", disabled=True)
                    desc = "Heater zone disabled"
            else:
                ev = ChangeZoneEvent(zone_id="Z_HEATER_STAGE", disabled=True)
                desc = "Heater zone disabled"

        events.append(GeneratedEvent(event=ev, generator_expected_feasible=True, description=desc))
        curr = apply_event(curr, ev)

    return events
