import { describe, expect, it } from "vitest";
import {
  applyEventClient,
  applyRelaxationAction,
  computeDiff,
  runOfflineMockRepair,
  tableDraughtScore,
} from "../engine";
import type { Instance, Plan } from "../types";

const sampleInstance: Instance = {
  schema_version: 1,
  venue: {
    width_m: 30,
    height_m: 20,
    grid_resolution_m: 0.5,
    entrances: [{ x: 1, y: 10 }],
    obstacles: [],
    zones: [
      { id: "Z1", type: "draught", polygon: [[0, 6], [4, 6], [4, 14], [0, 14]] },
    ],
  },
  tables: [
    { id: "T1", x: 3, y: 10, capacity: 8 },
    { id: "T2", x: 18, y: 10, capacity: 8 },
    { id: "T3", x: 20, y: 10, capacity: 8 },
  ],
  families: [
    {
      id: "F1",
      side: "bride",
      members: [{ id: "G1", age_band: "elder", wheelchair: false, cold_sensitive: true }],
    },
    {
      id: "F2",
      side: "groom",
      members: [{ id: "G2", age_band: "adult", wheelchair: false, cold_sensitive: false }],
    },
  ],
  constraints: {
    must_separate: [],
    must_together: [],
    fixed: [{ family: "F1", table: "T2" }],
    affinity: [],
  },
  config: { min_separation_m: 6, draught_threshold: 0.3, wheelchair_clearance_m: 1.2 },
};

describe("frontend engine", () => {
  it("computes higher draught score near draught zone", () => {
    const d1 = tableDraughtScore(sampleInstance.tables[0], sampleInstance);
    const d2 = tableDraughtScore(sampleInstance.tables[1], sampleInstance);
    expect(d1).toBeGreaterThan(0.3);
    expect(d2).toBeLessThan(0.3);
  });

  it("explains infeasible blocked pinned table and restores feasibility on relaxation", () => {
    const blocked = applyEventClient(sampleInstance, { kind: "BLOCK_TABLE", table_id: "T2" });
    const prevPlan: Plan = { assignments: { F1: "T2", F2: "T3" } };
    const res = runOfflineMockRepair(blocked, prevPlan);
    expect(res.status).toBe("INFEASIBLE");
    expect(res.explanation?.conflicts.length).toBeGreaterThanOrEqual(2);

    const relaxed = applyRelaxationAction(blocked, res.explanation!.relaxations[0].relax_action!);
    const res2 = runOfflineMockRepair(relaxed, prevPlan);
    expect(res2.status).toBe("COMPLETED");
    expect(res2.plan).not.toBeNull();
    const diff = computeDiff(relaxed, prevPlan, res2.plan!);
    expect(diff.length).toBeLessThanOrEqual(1);
  });
});
