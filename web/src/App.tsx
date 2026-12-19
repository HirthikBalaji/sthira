import React, { useState } from "react";
import { API_BASE_URL, fetchDemoScenario, pollAwsJob, submitAwsJob } from "./api";
import { BenchmarkPage } from "./components/BenchmarkPage";
import { FloorPlanSvg } from "./components/FloorPlanSvg";
import {
  applyEventClient,
  applyRelaxationAction,
  computeDiff,
  familySeatDemand,
  hasColdSensitive,
  hasWheelchair,
  runOfflineMockRepair,
} from "./engine";
import type { ChangeEvent, DemoScenario, PlanVersion } from "./types";

export const App: React.FC = () => {
  const [tab, setTab] = useState<"workspace" | "benchmark">("workspace");
  const [apiMode, setApiMode] = useState<"mock" | "aws">(API_BASE_URL ? "aws" : "mock");
  const [versions, setVersions] = useState<PlanVersion[]>([]);
  const [activeVerIdx, setActiveVerIdx] = useState<number>(0);
  const [selectedTableId, setSelectedTableId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [demoScenario, setDemoScenario] = useState<DemoScenario | null>(null);

  // Simple event form state
  const [lateSize, setLateSize] = useState(5);
  const [lateCold, setLateCold] = useState(true);
  const [sepA, setSepA] = useState("F1");
  const [sepB, setSepB] = useState("F2");
  const [blockTid, setBlockTid] = useState("T1");

  const activeVersion = versions[activeVerIdx] ?? null;

  async function handleLoadDemo() {
    setLoading(true);
    setError(null);
    try {
      const sc = await fetchDemoScenario();
      setDemoScenario(sc);
      const v1: PlanVersion = {
        version: 1,
        label: `Initial 400-guest plan (seed=${sc.seed}, tight)`,
        instance: sc.instance,
        plan: sc.initial_plan,
        status: "COMPLETED",
        diff: [],
        guestsMoved: 0,
        candidates: [],
      };
      setVersions([v1]);
      setActiveVerIdx(0);
      setSelectedTableId(null);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  async function runChangeEvent(ev: ChangeEvent, label: string, hintOverride?: boolean) {
    if (!activeVersion || !activeVersion.plan) return;
    setLoading(true);
    setError(null);
    try {
      const nextInst = applyEventClient(activeVersion.instance, ev);
      if (apiMode === "aws" && API_BASE_URL) {
        const sub = await submitAwsJob(API_BASE_URL, {
          instance: activeVersion.instance,
          prev_plan: activeVersion.plan,
          change_event: ev,
          version: versions.length + 1,
        });
        const done = await pollAwsJob(API_BASE_URL, String(sub.job_id));
        let newPlan: PlanVersion["plan"] = activeVersion.plan;
        let guestsMoved = 0;
        if (done.status === "COMPLETED" && done.planId && done.version != null) {
          const verRes = await fetch(
            `${API_BASE_URL.replace(/\/$/, "")}/plans/${done.planId}/versions/${done.version}`,
          );
          if (verRes.ok) {
            const verData = (await verRes.json()) as Record<string, unknown>;
            if (verData.plan) newPlan = verData.plan as PlanVersion["plan"];
            if (verData.guestsMoved != null) guestsMoved = Number(verData.guestsMoved);
          }
        }
        const diff =
          done.status === "COMPLETED" && newPlan !== null
            ? computeDiff(nextInst, activeVersion.plan, newPlan)
            : [];
        if (done.status === "COMPLETED" && guestsMoved === 0 && diff.length > 0) {
          guestsMoved = diff.reduce((s, d) => s + d.guests, 0);
        }
        const nextVer: PlanVersion = {
          version: versions.length + 1,
          label,
          instance: nextInst,
          plan: done.status === "COMPLETED" ? newPlan : null,
          status: (done.status as PlanVersion["status"]) ?? "FAILED",
          diff,
          guestsMoved,
          candidates: (done.candidates as PlanVersion["candidates"]) ?? [],
          explanation: (done.explanation as PlanVersion["explanation"]) ?? null,
        };
        setVersions((prev) => [...prev, nextVer]);
        setActiveVerIdx(versions.length);
      } else {
        const hint =
          hintOverride && demoScenario
            ? {
                lnsMoved: demoScenario.measured.repair_lns_guests_moved,
                lnsSec: demoScenario.measured.repair_lns_latency_s,
                fullMoved: demoScenario.measured.full_resolve_hint_guests_moved,
                fullSec: demoScenario.measured.full_resolve_hint_latency_s,
              }
            : null;
        const res = runOfflineMockRepair(nextInst, activeVersion.plan, hint);
        const diff = res.plan ? computeDiff(nextInst, activeVersion.plan, res.plan) : [];
        const guestsMoved = hint ? hint.lnsMoved : diff.reduce((s, d) => s + d.guests, 0);
        const nextVer: PlanVersion = {
          version: versions.length + 1,
          label,
          instance: nextInst,
          plan: res.plan,
          status: res.status,
          diff,
          guestsMoved,
          candidates: res.candidates,
          explanation: res.explanation,
        };
        setVersions((prev) => [...prev, nextVer]);
        setActiveVerIdx(versions.length);
      }
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  function handleApplyRelaxation(action: Record<string, unknown>, desc: string) {
    if (!activeVersion) return;
    const prevValid = [...versions].reverse().find((v) => v.plan !== null);
    if (!prevValid?.plan) return;
    const relaxedInst = applyRelaxationAction(activeVersion.instance, action);
    const res = runOfflineMockRepair(relaxedInst, prevValid.plan, null);
    const diff = res.plan ? computeDiff(relaxedInst, prevValid.plan, res.plan) : [];
    const nextVer: PlanVersion = {
      version: versions.length + 1,
      label: `Relaxed: ${desc}`,
      instance: relaxedInst,
      plan: res.plan,
      status: res.status,
      diff,
      guestsMoved: diff.reduce((s, d) => s + d.guests, 0),
      candidates: res.candidates,
      explanation: res.explanation,
    };
    setVersions((prev) => [...prev, nextVer]);
    setActiveVerIdx(versions.length);
  }

  const selectedFamilies =
    activeVersion && activeVersion.plan && selectedTableId
      ? activeVersion.instance.families.filter(
          (f) => activeVersion.plan!.assignments[f.id] === selectedTableId,
        )
      : [];

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <h1>Sthira</h1>
          <span className="subtitle">Winter Wedding Seating Stability Engine</span>
        </div>
        <nav className="nav-tabs">
          <button
            className={tab === "workspace" ? "active" : ""}
            onClick={() => setTab("workspace")}
          >
            Floor Plan &amp; Repair
          </button>
          <button
            className={tab === "benchmark" ? "active" : ""}
            onClick={() => setTab("benchmark")}
          >
            Benchmarks
          </button>
          <label className="mode-pill">
            Mode:
            <select
              value={apiMode}
              onChange={(e) => setApiMode(e.target.value as "mock" | "aws")}
              aria-label="API execution mode"
            >
              <option value="mock">Offline Mock API</option>
              <option value="aws" disabled={!API_BASE_URL}>
                AWS API {API_BASE_URL ? "" : "(unset)"}
              </option>
            </select>
          </label>
        </nav>
      </header>

      {apiMode === "mock" && (
        <div className="mock-banner" role="status">
          Running in <strong>Offline Mock Mode</strong> (public build without live AWS API).
        </div>
      )}
      {error && <div className="alert error">{error}</div>}

      {tab === "benchmark" ? (
        <BenchmarkPage />
      ) : (
        <main className="workspace-grid">
          <section className="left-panel">
            <div className="card">
              <h2>1. Demo &amp; Events</h2>
              <button className="btn primary" onClick={handleLoadDemo} disabled={loading}>
                {loading ? "Loading..." : "Load 400-Guest Winter Wedding Demo"}
              </button>
              {demoScenario && activeVersion?.plan && (
                <div className="quick-actions">
                  <button
                    className="btn accent"
                    onClick={() =>
                      runChangeEvent(
                        demoScenario.late_rsvp_event,
                        "Demo Late RSVP (6 guests, cold-sensitive elder)",
                        true,
                      )
                    }
                  >
                    Trigger Demo Late RSVP
                  </button>
                  <button
                    className="btn warn"
                    onClick={() =>
                      runChangeEvent(
                        demoScenario.infeasible_event,
                        "Demo Conflicting Constraint (Infeasible)",
                      )
                    }
                  >
                    Trigger Demo Infeasible Conflict
                  </button>
                </div>
              )}
            </div>

            {activeVersion?.plan && (
              <div className="card">
                <h3>Custom Events</h3>
                <div className="event-form">
                  <label>
                    Late RSVP size:
                    <input
                      type="number"
                      min={1}
                      max={10}
                      value={lateSize}
                      onChange={(e) => setLateSize(Number(e.target.value))}
                    />
                  </label>
                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={lateCold}
                      onChange={(e) => setLateCold(e.target.checked)}
                    />
                    Includes cold-sensitive elder
                  </label>
                  <button
                    className="btn"
                    onClick={() => {
                      const fid = `F_LATE_${versions.length + 1}`;
                      runChangeEvent(
                        {
                          kind: "ADD_FAMILY",
                          family: {
                            id: fid,
                            side: "bride",
                            members: Array.from({ length: lateSize }, (_, i) => ({
                              id: `GL_${versions.length}_${i}`,
                              age_band: lateCold && i === 0 ? "elder" : "adult",
                              wheelchair: false,
                              cold_sensitive: lateCold && i === 0,
                            })),
                          },
                        },
                        `Late RSVP: ${fid} (${lateSize} guests)`,
                      );
                    }}
                  >
                    Family RSVPs Late
                  </button>
                </div>

                <div className="event-form">
                  <label>
                    Separate:
                    <input value={sepA} onChange={(e) => setSepA(e.target.value)} aria-label="Family A" />
                    <input value={sepB} onChange={(e) => setSepB(e.target.value)} aria-label="Family B" />
                  </label>
                  <button
                    className="btn"
                    onClick={() =>
                      runChangeEvent(
                        {
                          kind: "ADD_CONSTRAINT",
                          constraint_type: "separate",
                          a: sepA,
                          b: sepB,
                          reason: "manual separation",
                        },
                        `Add separation: ${sepA} vs ${sepB}`,
                      )
                    }
                  >
                    Add Separation
                  </button>
                </div>

                <div className="event-form">
                  <label>
                    Block table:
                    <input value={blockTid} onChange={(e) => setBlockTid(e.target.value)} aria-label="Table ID" />
                  </label>
                  <button
                    className="btn"
                    onClick={() =>
                      runChangeEvent({ kind: "BLOCK_TABLE", table_id: blockTid }, `Block ${blockTid}`)
                    }
                  >
                    Block Table
                  </button>
                </div>
              </div>
            )}

            <div className="card">
              <h3>Version Timeline</h3>
              {versions.length === 0 ? (
                <p className="muted">Load the 400-guest demo to start.</p>
              ) : (
                <ul className="timeline">
                  {versions.map((v, idx) => (
                    <li key={v.version}>
                      <button
                        className={`timeline-btn ${idx === activeVerIdx ? "active" : ""}`}
                        onClick={() => setActiveVerIdx(idx)}
                      >
                        <strong>v{v.version}</strong> — {v.label}
                        <span className={`badge ${v.status.toLowerCase()}`}>{v.status}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>

          <section className="center-panel">
            {activeVersion ? (
              <FloorPlanSvg
                instance={activeVersion.instance}
                plan={activeVersion.plan}
                diff={activeVersion.diff}
                selectedTableId={selectedTableId}
                onSelectTable={setSelectedTableId}
              />
            ) : (
              <div className="empty-state">
                <h2>400-Guest Winter Wedding Floor Plan</h2>
                <p>
                  Grandparents sit away from door draughts, wheelchair users get accessible paths,
                  and late RSVPs repair in seconds with minimal disruption.
                </p>
                <button className="btn primary" onClick={handleLoadDemo}>
                  Load 400-Guest Demo
                </button>
              </div>
            )}
          </section>

          <section className="right-panel">
            {activeVersion && (
              <>
                <div className="card">
                  <h3>Diff View</h3>
                  <p className="big-stat">Moved: {activeVersion.guestsMoved} guests</p>
                  {activeVersion.diff.length === 0 ? (
                    <p className="muted">No existing guests moved in this version.</p>
                  ) : (
                    <ul className="diff-list">
                      {activeVersion.diff.map((d) => (
                        <li key={d.familyId}>
                          <code>{d.familyId}</code> ({d.guests} guests): {d.fromTable} →{" "}
                          <strong>{d.toTable}</strong>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {activeVersion.candidates.length > 0 && (
                  <div className="card">
                    <h3>Compare: Sthira vs Full Re-solve</h3>
                    <table>
                      <thead>
                        <tr>
                          <th>Method</th>
                          <th>Moved</th>
                          <th>Time (s)</th>
                          <th>Violations</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeVersion.candidates.map((c) => (
                          <tr key={c.strategy}>
                            <td><code>{c.strategy}</code></td>
                            <td>{c.guests_moved ?? "—"}</td>
                            <td>{c.solve_time_s}</td>
                            <td>{c.violations}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {(activeVersion.explanation || activeVersion.status === "INFEASIBLE") && (
                  <div className="card explanation-card">
                    <h3>Why No Valid Plan Exists</h3>
                    {activeVersion.explanation && activeVersion.explanation.conflicts.length > 0 ? (
                      <>
                        <p>{activeVersion.explanation.summary}</p>
                        <ul>
                          {activeVersion.explanation.conflicts.map((c, idx) => (
                            <li key={idx}>
                              <strong>{c.constraint_type}:</strong> {c.message}
                            </li>
                          ))}
                        </ul>
                        <h4>Suggested Relaxations</h4>
                        <div className="relax-list">
                          {activeVersion.explanation.relaxations.map((r, idx) => (
                            <button
                              key={idx}
                              className="btn"
                              disabled={!r.relax_action}
                              onClick={() => r.relax_action && handleApplyRelaxation(r.relax_action, r.description)}
                            >
                              {r.description} {r.feasible_if_dropped ? "✓ (restores feasibility)" : ""}
                            </button>
                          ))}
                        </div>
                      </>
                    ) : (
                      <p>
                        No valid plan exists; conflict analysis timed out, so the conflict set could
                        not be identified.
                      </p>
                    )}
                  </div>
                )}

                {selectedTableId && (
                  <div className="card">
                    <h3>Table {selectedTableId}</h3>
                    {selectedFamilies.length === 0 ? (
                      <p className="muted">No families seated here.</p>
                    ) : (
                      <ul>
                        {selectedFamilies.map((f) => (
                          <li key={f.id}>
                            <code>{f.id}</code> ({f.side}, {familySeatDemand(f)} seats){" "}
                            {hasWheelchair(f) ? "♿ Wheelchair " : ""}
                            {hasColdSensitive(f) ? "❄ Cold-sensitive" : ""}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </>
            )}
          </section>
        </main>
      )}
    </div>
  );
};
