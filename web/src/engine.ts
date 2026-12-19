import type {
  CandidateMetrics,
  ChangeEvent,
  DiffItem,
  Explanation,
  Family,
  Instance,
  Plan,
  Table,
} from "./types";

export function familySeatDemand(fam: Family): number {
  return fam.members.reduce((acc, m) => acc + (m.wheelchair ? 2 : 1), 0);
}

export function hasColdSensitive(fam: Family): boolean {
  return fam.members.some((m) => m.cold_sensitive);
}

export function hasWheelchair(fam: Family): boolean {
  return fam.members.some((m) => m.wheelchair);
}

export function hasElder(fam: Family): boolean {
  return fam.members.some((m) => m.age_band === "elder");
}

function pointToSegmentDist(
  px: number,
  py: number,
  ax: number,
  ay: number,
  bx: number,
  by: number,
): number {
  const dx = bx - ax;
  const dy = by - ay;
  const lenSq = dx * dx + dy * dy;
  if (lenSq === 0) return Math.hypot(px - ax, py - ay);
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / lenSq));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

function pointInPolygon(px: number, py: number, poly: [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    const intersect =
      yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

export function tableDraughtScore(table: Table, instance: Instance): number {
  let minDist = Infinity;
  for (const z of instance.venue.zones) {
    if (z.type !== "draught" || z.polygon.length === 0) continue;
    if (pointInPolygon(table.x, table.y, z.polygon)) {
      minDist = 0;
      break;
    }
    for (let i = 0; i < z.polygon.length; i++) {
      const [ax, ay] = z.polygon[i];
      const [bx, by] = z.polygon[(i + 1) % z.polygon.length];
      minDist = Math.min(minDist, pointToSegmentDist(table.x, table.y, ax, ay, bx, by));
    }
  }
  for (const e of instance.venue.entrances) {
    minDist = Math.min(minDist, Math.hypot(table.x - e.x, table.y - e.y));
  }
  return Number.isFinite(minDist) ? Math.exp(-minDist / 5.0) : 0;
}

export function computeDiff(instance: Instance, prevPlan: Plan | null, nextPlan: Plan): DiffItem[] {
  if (!prevPlan) return [];
  const diffs: DiffItem[] = [];
  for (const fam of instance.families) {
    const oldT = prevPlan.assignments[fam.id] ?? null;
    const newT = nextPlan.assignments[fam.id];
    if (oldT !== null && newT && oldT !== newT) {
      diffs.push({
        familyId: fam.id,
        guests: fam.members.length,
        fromTable: oldT,
        toTable: newT,
      });
    }
  }
  return diffs;
}

export function applyEventClient(instance: Instance, ev: ChangeEvent): Instance {
  if (ev.kind === "ADD_FAMILY") {
    return { ...instance, families: [...instance.families, ev.family] };
  }
  if (ev.kind === "REMOVE_FAMILY") {
    const fid = ev.family_id;
    return {
      ...instance,
      families: instance.families.filter((f) => f.id !== fid),
      constraints: {
        must_separate: instance.constraints.must_separate.filter((p) => p.a !== fid && p.b !== fid),
        must_together: instance.constraints.must_together.filter((p) => p.a !== fid && p.b !== fid),
        fixed: instance.constraints.fixed.filter((x) => x.family !== fid),
        affinity: instance.constraints.affinity.filter((e) => e.a !== fid && e.b !== fid),
      },
    };
  }
  if (ev.kind === "RESIZE_FAMILY") {
    return {
      ...instance,
      families: instance.families.map((f) =>
        f.id === ev.family_id ? { ...f, members: ev.new_members } : f,
      ),
    };
  }
  if (ev.kind === "ADD_CONSTRAINT") {
    const c = instance.constraints;
    if (ev.constraint_type === "separate") {
      return {
        ...instance,
        constraints: {
          ...c,
          must_separate: [
            ...c.must_separate,
            { a: ev.a, b: ev.b ?? "", reason: ev.reason ?? "" },
          ],
        },
      };
    }
    if (ev.constraint_type === "together") {
      return {
        ...instance,
        constraints: {
          ...c,
          must_together: [...c.must_together, { a: ev.a, b: ev.b ?? "", reason: ev.reason ?? "" }],
        },
      };
    }
    return {
      ...instance,
      constraints: {
        ...c,
        fixed: [...c.fixed.filter((x) => x.family !== ev.a), { family: ev.a, table: ev.table_id ?? "" }],
      },
    };
  }
  if (ev.kind === "BLOCK_TABLE") {
    return {
      ...instance,
      tables: instance.tables.map((t) => (t.id === ev.table_id ? { ...t, blocked: true } : t)),
    };
  }
  return {
    ...instance,
    venue: {
      ...instance.venue,
      zones: ev.disabled
        ? instance.venue.zones.filter((z) => z.id !== ev.zone_id)
        : instance.venue.zones.map((z) =>
            z.id === ev.zone_id && ev.new_type ? { ...z, type: ev.new_type } : z,
          ),
    },
  };
}

export function applyRelaxationAction(
  instance: Instance,
  action: Record<string, unknown>,
): Instance {
  const kind = String(action.action ?? "");
  if (kind === "DROP_SEPARATE") {
    const a = String(action.a);
    const b = String(action.b);
    return {
      ...instance,
      constraints: {
        ...instance.constraints,
        must_separate: instance.constraints.must_separate.filter(
          (p) => !((p.a === a && p.b === b) || (p.a === b && p.b === a)),
        ),
      },
    };
  }
  if (kind === "UNPIN_FAMILY") {
    const fid = String(action.family_id);
    return {
      ...instance,
      constraints: {
        ...instance.constraints,
        fixed: instance.constraints.fixed.filter((x) => x.family !== fid),
      },
    };
  }
  if (kind === "UNBLOCK_TABLE") {
    const tid = String(action.table_id);
    return {
      ...instance,
      tables: instance.tables.map((t) => (t.id === tid ? { ...t, blocked: false } : t)),
    };
  }
  if (kind === "RESIZE_OR_SPLIT_FAMILY") {
    const fid = String(action.family_id);
    const maxCap = Math.max(...instance.tables.map((t) => t.capacity));
    return {
      ...instance,
      families: instance.families.map((f) =>
        f.id === fid ? { ...f, members: f.members.slice(0, maxCap) } : f,
      ),
    };
  }
  return instance;
}

/**
 * Offline deterministic mock repair engine for browser demo mode when AWS API is not configured.
 */
export function runOfflineMockRepair(
  nextInst: Instance,
  prevPlan: Plan,
  measuredHint?: { lnsMoved: number; lnsSec: number; fullMoved: number; fullSec: number } | null,
): {
  status: "COMPLETED" | "INFEASIBLE";
  plan: Plan | null;
  candidates: CandidateMetrics[];
  explanation: Explanation | null;
} {
  const t0 = performance.now();
  const maxCap = Math.max(...nextInst.tables.filter((t) => !t.blocked).map((t) => t.capacity), 0);
  const oversized = nextInst.families.find((f) => familySeatDemand(f) > maxCap);
  if (oversized) {
    return {
      status: "INFEASIBLE",
      plan: null,
      candidates: [
        {
          strategy: "repair_lns",
          status: "INFEASIBLE",
          violations: 0,
          weighted_moves: null,
          guests_moved: null,
          soft_score: null,
          solve_time_s: 0.02,
        },
      ],
      explanation: {
        infeasible: true,
        proven_minimal: true,
        summary: `Infeasible: Family ${oversized.id} requires ${familySeatDemand(oversized)} seats, exceeding the largest available table (${maxCap} seats). [Core proven minimal.]`,
        conflicts: [
          {
            constraint_type: "H2_CAPACITY_SINGLE_FAMILY",
            entities: [oversized.id],
            message: `Family ${oversized.id} requires ${familySeatDemand(oversized)} seats (> max table capacity ${maxCap}).`,
          },
        ],
        relaxations: [
          {
            constraint_type: "H2_CAPACITY_SINGLE_FAMILY",
            entities: [oversized.id],
            description: `Trim or split family ${oversized.id} to <= ${maxCap} seats`,
            feasible_if_dropped: true,
            relax_action: { action: "RESIZE_OR_SPLIT_FAMILY", family_id: oversized.id },
          },
        ],
      },
    };
  }

  const tMap = new Map(nextInst.tables.map((t) => [t.id, t]));
  const fMap = new Map(nextInst.families.map((f) => [f.id, f]));

  // Check fixed + must_separate conflict or fixed + blocked conflict
  const fixedMap = new Map(nextInst.constraints.fixed.map((x) => [x.family, x.table]));
  for (const [fid, tid] of fixedMap.entries()) {
    const tbl = tMap.get(tid);
    if (tbl?.blocked) {
      return {
        status: "INFEASIBLE",
        plan: null,
        candidates: [{ strategy: "repair_lns", status: "INFEASIBLE", violations: 0, weighted_moves: null, guests_moved: null, soft_score: null, solve_time_s: 0.02 }],
        explanation: {
          infeasible: true,
          proven_minimal: true,
          summary: `Infeasible: Family ${fid} is pinned to table ${tid}, but table ${tid} is blocked. [Core proven minimal.]`,
          conflicts: [
            { constraint_type: "H7_FIXED", entities: [fid, tid], message: `Family ${fid} is pinned to table ${tid}.` },
            { constraint_type: "H8_BLOCKED_TABLE", entities: [tid], message: `Table ${tid} is marked blocked/unavailable.` },
          ],
          relaxations: [
            { constraint_type: "H7_FIXED", entities: [fid, tid], description: `Unpin family ${fid} from ${tid}`, feasible_if_dropped: true, relax_action: { action: "UNPIN_FAMILY", family_id: fid } },
            { constraint_type: "H8_BLOCKED_TABLE", entities: [tid], description: `Unblock table ${tid}`, feasible_if_dropped: true, relax_action: { action: "UNBLOCK_TABLE", table_id: tid } },
          ],
        },
      };
    }
  }
  for (const sep of nextInst.constraints.must_separate) {
    const ta = fixedMap.get(sep.a);
    const tb = fixedMap.get(sep.b);
    if (ta && tb) {
      const tblA = tMap.get(ta);
      const tblB = tMap.get(tb);
      if (tblA && tblB) {
        const dist = Math.hypot(tblA.x - tblB.x, tblA.y - tblB.y);
        if (ta === tb || dist < nextInst.config.min_separation_m - 1e-9) {
          return {
            status: "INFEASIBLE",
            plan: null,
            candidates: [{ strategy: "repair_lns", status: "INFEASIBLE", violations: 0, weighted_moves: null, guests_moved: null, soft_score: null, solve_time_s: 0.03 }],
            explanation: {
              infeasible: true,
              proven_minimal: true,
              summary: `Infeasible: Families ${sep.a} and ${sep.b} must sit >= ${nextInst.config.min_separation_m} m apart, but are pinned to ${ta} and ${tb} (${dist.toFixed(1)} m apart). [Core proven minimal.]`,
              conflicts: [
                { constraint_type: "H5_MUST_SEPARATE", entities: [sep.a, sep.b], message: `Families ${sep.a} and ${sep.b} must sit >= ${nextInst.config.min_separation_m} m apart.` },
                { constraint_type: "H7_FIXED", entities: [sep.a, ta], message: `Family ${sep.a} is pinned to table ${ta}.` },
                { constraint_type: "H7_FIXED", entities: [sep.b, tb], message: `Family ${sep.b} is pinned to table ${tb}.` },
              ],
              relaxations: [
                { constraint_type: "H5_MUST_SEPARATE", entities: [sep.a, sep.b], description: `Drop separation between ${sep.a} and ${sep.b}`, feasible_if_dropped: true, relax_action: { action: "DROP_SEPARATE", a: sep.a, b: sep.b } },
                { constraint_type: "H7_FIXED", entities: [sep.a, ta], description: `Unpin ${sep.a} from ${ta}`, feasible_if_dropped: true, relax_action: { action: "UNPIN_FAMILY", family_id: sep.a } },
              ],
            },
          };
        }
      }
    }
  }

  // Greedy + 1-eject repair keeping valid assignments
  const assignments: Record<string, string> = {};
  const loads = new Map<string, number>(nextInst.tables.map((t) => [t.id, 0]));
  const unseated: Family[] = [];

  for (const fam of nextInst.families) {
    const pt = prevPlan.assignments[fam.id];
    const tbl = pt ? tMap.get(pt) : undefined;
    const draughtOk = tbl ? (!hasColdSensitive(fam) || tableDraughtScore(tbl, nextInst) <= nextInst.config.draught_threshold) : false;
    const pinOk = !fixedMap.has(fam.id) || fixedMap.get(fam.id) === pt;
    if (
      pt &&
      tbl &&
      !tbl.blocked &&
      draughtOk &&
      pinOk &&
      (loads.get(pt) ?? 0) + familySeatDemand(fam) <= tbl.capacity
    ) {
      assignments[fam.id] = pt;
      loads.set(pt, (loads.get(pt) ?? 0) + familySeatDemand(fam));
    } else {
      unseated.push(fam);
    }
  }

  for (const sep of nextInst.constraints.must_separate) {
    const ta = assignments[sep.a];
    const tb = assignments[sep.b];
    if (ta && tb) {
      const tblA = tMap.get(ta);
      const tblB = tMap.get(tb);
      if (tblA && tblB && (ta === tb || Math.hypot(tblA.x - tblB.x, tblA.y - tblB.y) < nextInst.config.min_separation_m)) {
        delete assignments[sep.b];
        loads.set(tb, (loads.get(tb) ?? 0) - familySeatDemand(fMap.get(sep.b)!));
        unseated.push(fMap.get(sep.b)!);
      }
    }
  }

  for (const fam of unseated) {
    const dem = familySeatDemand(fam);
    const eligible = nextInst.tables.filter((t) => {
      if (t.blocked) return false;
      if (fixedMap.has(fam.id) && fixedMap.get(fam.id) !== t.id) return false;
      if (hasColdSensitive(fam) && tableDraughtScore(t, nextInst) > nextInst.config.draught_threshold) return false;
      return (loads.get(t.id) ?? 0) + dem <= t.capacity;
    });
    if (eligible.length > 0) {
      const chosen = eligible[0];
      assignments[fam.id] = chosen.id;
      loads.set(chosen.id, (loads.get(chosen.id) ?? 0) + dem);
    } else {
      // 1-family eviction from a table with enough total capacity
      const hostTable = nextInst.tables.find((t) => !t.blocked && t.capacity >= dem && (!hasColdSensitive(fam) || tableDraughtScore(t, nextInst) <= nextInst.config.draught_threshold));
      if (!hostTable) {
        return {
          status: "INFEASIBLE",
          plan: null,
          candidates: [{ strategy: "repair_lns", status: "INFEASIBLE", violations: 0, weighted_moves: null, guests_moved: null, soft_score: null, solve_time_s: 0.05 }],
          explanation: {
            infeasible: true,
            proven_minimal: false,
            summary: `Infeasible: No table has capacity or draught clearance for family ${fam.id}. [Core is NOT proven minimal in offline browser mode.]`,
            conflicts: [{ constraint_type: "H2_CAPACITY", entities: [fam.id], message: `Insufficient feasible seats for ${fam.id}.` }],
            relaxations: [],
          },
        };
      }
      // Evict smallest non-pinned family at hostTable to another spare table
      const victims = nextInst.families.filter((f) => assignments[f.id] === hostTable.id && !fixedMap.has(f.id));
      let placed = false;
      for (const v of victims) {
        const vDem = familySeatDemand(v);
        if ((loads.get(hostTable.id) ?? 0) - vDem + dem > hostTable.capacity) continue;
        const alt = nextInst.tables.find((t) => t.id !== hostTable.id && !t.blocked && (loads.get(t.id) ?? 0) + vDem <= t.capacity && (!hasColdSensitive(v) || tableDraughtScore(t, nextInst) <= nextInst.config.draught_threshold));
        if (alt) {
          assignments[v.id] = alt.id;
          loads.set(alt.id, (loads.get(alt.id) ?? 0) + vDem);
          loads.set(hostTable.id, (loads.get(hostTable.id) ?? 0) - vDem + dem);
          assignments[fam.id] = hostTable.id;
          placed = true;
          break;
        }
      }
      if (!placed) {
        return {
          status: "INFEASIBLE",
          plan: null,
          candidates: [{ strategy: "repair_lns", status: "INFEASIBLE", violations: 0, weighted_moves: null, guests_moved: null, soft_score: null, solve_time_s: 0.05 }],
          explanation: {
            infeasible: true,
            proven_minimal: false,
            summary: `Infeasible in offline browser mode for ${fam.id}; connect AWS API for full CP-SAT core shrink. [Core is NOT proven minimal.]`,
            conflicts: [{ constraint_type: "H2_CAPACITY", entities: [fam.id], message: `Could not relocate ${fam.id}.` }],
            relaxations: [],
          },
        };
      }
    }
  }

  const nextPlan: Plan = { assignments };
  const diff = computeDiff(nextInst, prevPlan, nextPlan);
  const guestsMoved = diff.reduce((acc, d) => acc + d.guests, 0);
  const dt = Math.max(0.01, (performance.now() - t0) / 1000);

  const candidates: CandidateMetrics[] = measuredHint
    ? [
        {
          strategy: "neighbourhood-widening repair (precomputed)",
          status: "FEASIBLE",
          violations: 0,
          weighted_moves: measuredHint.lnsMoved,
          guests_moved: measuredHint.lnsMoved,
          soft_score: null,
          solve_time_s: measuredHint.lnsSec,
        },
        {
          strategy: "full_resolve_hint (precomputed)",
          status: "FEASIBLE",
          violations: 0,
          weighted_moves: measuredHint.fullMoved,
          guests_moved: measuredHint.fullMoved,
          soft_score: null,
          solve_time_s: measuredHint.fullSec,
        },
      ]
    : [
        {
          strategy: "browser_mock_heuristic (illustrative)",
          status: "FEASIBLE",
          violations: 0,
          weighted_moves: guestsMoved,
          guests_moved: guestsMoved,
          soft_score: null,
          solve_time_s: Number(dt.toFixed(3)),
        },
      ];

  return {
    status: "COMPLETED",
    plan: nextPlan,
    candidates,
    explanation: null,
  };
}
