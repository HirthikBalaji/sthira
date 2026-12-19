import type { DemoScenario } from "./types";

export const API_BASE_URL: string = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";

export async function fetchDemoScenario(): Promise<DemoScenario> {
  const base = import.meta.env.BASE_URL || "/";
  const res = await fetch(`${base}demo/scenario.json`);
  if (!res.ok) throw new Error(`Failed to load demo scenario (${res.status})`);
  return (await res.json()) as DemoScenario;
}

export async function fetchBenchmarkSummary(): Promise<Record<string, unknown>> {
  const base = import.meta.env.BASE_URL || "/";
  const res = await fetch(`${base}results/bench_full_summary.json`);
  if (!res.ok) throw new Error(`Failed to load benchmark summary (${res.status})`);
  return (await res.json()) as Record<string, unknown>;
}

export async function submitAwsJob(
  baseUrl: string,
  payload: Record<string, unknown>,
): Promise<Record<string, unknown>> {
  const r = await fetch(`${baseUrl.replace(/\/$/, "")}/jobs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) throw new Error(`POST /jobs failed (${r.status})`);
  return (await r.json()) as Record<string, unknown>;
}

export async function pollAwsJob(
  baseUrl: string,
  jobId: string,
  timeoutMs = 90000,
): Promise<Record<string, unknown>> {
  const start = Date.now();
  let delayMs = 1000;
  while (Date.now() - start < timeoutMs) {
    const r = await fetch(`${baseUrl.replace(/\/$/, "")}/jobs/${jobId}`);
    if (r.status === 429) {
      await new Promise((res) => setTimeout(res, delayMs));
      delayMs = Math.min(delayMs * 2, 16000);
      continue;
    }
    if (!r.ok) throw new Error(`GET /jobs/${jobId} failed (${r.status})`);
    delayMs = 1000;
    const data = (await r.json()) as Record<string, unknown>;
    if (data.status === "COMPLETED" || data.status === "INFEASIBLE" || data.status === "FAILED") {
      return data;
    }
    await new Promise((res) => setTimeout(res, 1000));
  }
  throw new Error(`Timed out polling job ${jobId}`);
}
