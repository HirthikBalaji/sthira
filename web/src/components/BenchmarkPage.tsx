import React, { useEffect, useState } from "react";
import { fetchBenchmarkSummary } from "../api";

interface SummaryCell {
  n_guests: number;
  profile: string;
  method: string;
  events: number;
  successes: number;
  invalid_returned: number;
  moved_med: number | null;
  moved_ci: [number, number] | null;
  moved_p95: number | null;
  soft_gap_pct_med: number | null;
  time_p50_s: number;
  time_p95_s: number;
}

export const BenchmarkPage: React.FC = () => {
  const [cells, setCells] = useState<SummaryCell[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchBenchmarkSummary()
      .then((d) => setCells((d.cells as SummaryCell[]) ?? []))
      .catch((e: unknown) => setError(String(e)));
  }, []);

  if (error) return <div className="alert error">Failed to load benchmark data: {error}</div>;

  return (
    <div className="bench-page">
      <h2>Measured Benchmark Results (from <code>results/bench_full_summary.json</code>)</h2>
      <p className="muted">
        All numbers and plots below are generated from real local runs (<code>shared_ref</code> mode,{" "}
        <code>num_workers=2</code>, 20 chains × 5 events per cell, 1,000-resample bootstrap 95% CIs).
      </p>

      <div className="charts-grid">
        <figure className="chart-card">
          <img src={`${import.meta.env.BASE_URL}results/pareto_quality_vs_moves.png`} alt="Quality vs Moves Pareto Sweep" />
          <figcaption>Quality vs Moves Pareto Sweep (neighbourhood-widening repair)</figcaption>
        </figure>
        <figure className="chart-card">
          <img src={`${import.meta.env.BASE_URL}results/guests_moved_by_method.png`} alt="Guests Moved by Method" />
          <figcaption>Median Guests Moved by Method (n = 400)</figcaption>
        </figure>
        <figure className="chart-card">
          <img src={`${import.meta.env.BASE_URL}results/latency_by_size.png`} alt="Repair Latency vs Guest Count" />
          <figcaption>Median Repair Latency vs Guest Count</figcaption>
        </figure>
        <figure className="chart-card">
          <img src={`${import.meta.env.BASE_URL}results/soft_score_drift.png`} alt="Soft-Score Drift Over Sequential Events" />
          <figcaption>Soft-Score Drift Across 5-Event Chain (n = 400, tight)</figcaption>
        </figure>
      </div>

      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Size</th>
              <th>Profile</th>
              <th>Method</th>
              <th>Succ / Total</th>
              <th>Invalid</th>
              <th>Moved Med [95% CI]</th>
              <th>Moved p95</th>
              <th>Soft Gap %</th>
              <th>Time p50 (s)</th>
              <th>Time p95 (s)</th>
            </tr>
          </thead>
          <tbody>
            {cells.map((c) => (
              <tr key={`${c.n_guests}-${c.profile}-${c.method}`}>
                <td>{c.n_guests}</td>
                <td>{c.profile}</td>
                <td><code>{c.method}</code></td>
                <td>{c.successes} / {c.events}</td>
                <td>{c.invalid_returned}</td>
                <td>{c.moved_med !== null && c.moved_ci ? `${c.moved_med} [${c.moved_ci[0]}, ${c.moved_ci[1]}]` : "—"}</td>
                <td>{c.moved_p95 ?? "—"}</td>
                <td>{c.soft_gap_pct_med !== null ? `${c.soft_gap_pct_med}%` : "—"}</td>
                <td>{c.time_p50_s}</td>
                <td>{c.time_p95_s}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
