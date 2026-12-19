export interface Point {
  x: number;
  y: number;
}

export interface Obstacle {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Zone {
  id: string;
  type: "draught" | "heater";
  polygon: [number, number][];
}

export interface Venue {
  width_m: number;
  height_m: number;
  grid_resolution_m: number;
  entrances: Point[];
  obstacles: Obstacle[];
  zones: Zone[];
}

export interface Table {
  id: string;
  x: number;
  y: number;
  capacity: number;
  blocked?: boolean;
  radius_m?: number;
}

export interface Member {
  id: string;
  age_band: "child" | "adult" | "elder";
  wheelchair: boolean;
  cold_sensitive: boolean;
}

export interface Family {
  id: string;
  side: "bride" | "groom" | "both";
  members: Member[];
}

export interface PairConstraint {
  a: string;
  b: string;
  reason?: string;
}

export interface FixedConstraint {
  family: string;
  table: string;
}

export interface AffinityEdge {
  a: string;
  b: string;
  w: number;
}

export interface Constraints {
  must_separate: PairConstraint[];
  must_together: PairConstraint[];
  fixed: FixedConstraint[];
  affinity: AffinityEdge[];
}

export interface Config {
  min_separation_m: number;
  draught_threshold: number;
  wheelchair_clearance_m: number;
}

export interface Instance {
  schema_version: number;
  venue: Venue;
  tables: Table[];
  families: Family[];
  constraints: Constraints;
  config: Config;
  seed?: number;
}

export interface Plan {
  assignments: Record<string, string>;
  metadata?: Record<string, unknown>;
}

export type ChangeEvent =
  | { kind: "ADD_FAMILY"; family: Family }
  | { kind: "REMOVE_FAMILY"; family_id: string }
  | { kind: "RESIZE_FAMILY"; family_id: string; new_members: Member[] }
  | {
      kind: "ADD_CONSTRAINT";
      constraint_type: "separate" | "together" | "fixed";
      a: string;
      b?: string;
      table_id?: string;
      reason?: string;
    }
  | { kind: "BLOCK_TABLE"; table_id: string }
  | { kind: "CHANGE_ZONE"; zone_id: string; disabled?: boolean; new_type?: "draught" | "heater" };

export interface ConflictItem {
  constraint_type: string;
  entities: string[];
  message: string;
}

export interface RelaxationSuggestion {
  constraint_type: string;
  entities: string[];
  description: string;
  feasible_if_dropped: boolean;
  relax_action?: Record<string, unknown> | null;
}

export interface Explanation {
  infeasible: boolean;
  proven_minimal: boolean;
  summary: string;
  conflicts: ConflictItem[];
  relaxations: RelaxationSuggestion[];
  elapsed_s?: number;
}

export interface CandidateMetrics {
  strategy: string;
  status: string;
  violations: number;
  weighted_moves: number | null;
  guests_moved: number | null;
  soft_score: number | null;
  solve_time_s: number;
}

export interface DiffItem {
  familyId: string;
  guests: number;
  fromTable: string | null;
  toTable: string;
}

export interface PlanVersion {
  version: number;
  label: string;
  instance: Instance;
  plan: Plan | null;
  status: "COMPLETED" | "INFEASIBLE" | "FAILED";
  diff: DiffItem[];
  guestsMoved: number;
  candidates: CandidateMetrics[];
  explanation?: Explanation | null;
}

export interface DemoScenario {
  seed: number;
  n_guests: number;
  profile: string;
  fill_ratio: number;
  instance: Instance;
  initial_plan: Plan;
  late_rsvp_event: ChangeEvent;
  infeasible_event: ChangeEvent;
  measured: {
    repair_lns_guests_moved: number;
    repair_lns_latency_s: number;
    full_resolve_hint_guests_moved: number;
    full_resolve_hint_latency_s: number;
  };
}
