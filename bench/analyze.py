"""Analyze benchmark JSON with bootstrap 95% CIs and regenerate docs/BENCHMARK.md."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def _bootstrap_median_ci(
    vals: np.ndarray, n_boot: int = 1000, seed: int = 42
) -> tuple[float, float, float]:
    med = float(np.median(vals))
    if len(vals) < 2:
        return med, med, med
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(vals), size=(n_boot, len(vals)))
    boots = np.median(vals[idx], axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return med, float(lo), float(hi)


def build_summary(data: dict[str, Any]) -> dict[str, Any]:
    df = pd.DataFrame(data.get("rows", []))
    if df.empty:
        return {
            "cells": [],
            "drift": [],
            "failures": data.get("failures", []),
            "n800": data.get("n800", []),
        }

    cells: list[dict[str, Any]] = []
    for (n, prof, method), grp in df.groupby(["n_guests", "profile", "method"]):
        succ = grp[grp["success"]]
        moves = succ["guests_moved"].dropna().to_numpy(dtype=float)
        times = grp["solve_time_s"].dropna().to_numpy(dtype=float)
        if len(moves) > 0:
            m_med, m_lo, m_hi = _bootstrap_median_ci(moves)
            m_p95 = float(np.percentile(moves, 95))
        else:
            m_med = m_lo = m_hi = m_p95 = float("nan")

        t_med, t_lo, t_hi = _bootstrap_median_ci(times) if len(times) > 0 else (0.0, 0.0, 0.0)
        t_p95 = float(np.percentile(times, 95)) if len(times) > 0 else 0.0

        valid_ref = succ.dropna(subset=["soft_score", "ref_soft_score"])
        if not valid_ref.empty:
            gaps = (
                (valid_ref["ref_soft_score"] - valid_ref["soft_score"])
                / valid_ref["ref_soft_score"].abs().clip(lower=1e-9)
                * 100.0
            ).to_numpy(dtype=float)
            g_med = float(np.median(gaps))
        else:
            g_med = float("nan")

        cells.append(
            {
                "n_guests": int(n),
                "profile": str(prof),
                "method": str(method),
                "events": int(len(grp)),
                "successes": int(len(succ)),
                "failures": int(len(grp) - len(succ)),
                "invalid_returned": int(grp["returned_invalid"].sum()),
                "moved_med": round(m_med, 2) if not np.isnan(m_med) else None,
                "moved_ci": [round(m_lo, 2), round(m_hi, 2)] if not np.isnan(m_med) else None,
                "moved_p95": round(m_p95, 2) if not np.isnan(m_p95) else None,
                "soft_gap_pct_med": round(g_med, 2) if not np.isnan(g_med) else None,
                "time_p50_s": round(t_med, 3),
                "time_ci": [round(t_lo, 3), round(t_hi, 3)],
                "time_p95_s": round(t_p95, 3),
            }
        )

    # Soft-score drift by event step (for n=400 if present, else max size)
    drift: list[dict[str, Any]] = []
    target_n = 400 if 400 in df["n_guests"].unique() else int(df["n_guests"].max())
    d_df = df[(df["n_guests"] == target_n) & df["success"]]
    for (prof, method, step), grp in d_df.groupby(["profile", "method", "step"]):
        valid_r = grp.dropna(subset=["soft_score", "ref_soft_score"])
        if not valid_r.empty:
            gap_pct = (
                (valid_r["ref_soft_score"] - valid_r["soft_score"])
                / valid_r["ref_soft_score"].abs().clip(lower=1e-9)
                * 100.0
            )
            drift.append(
                {
                    "n_guests": target_n,
                    "profile": str(prof),
                    "method": str(method),
                    "step": int(step),
                    "soft_gap_pct_med": round(float(np.median(gap_pct)), 2),
                }
            )

    return {
        "config": data.get("config", {}),
        "cells": cells,
        "drift": drift,
        "failures": data.get("failures", []),
        "n800": data.get("n800", []),
    }


def render_markdown(summary: dict[str, Any]) -> str:
    cfg = summary.get("config", {})
    mode = cfg.get("mode", "shared_ref")
    lines: list[str] = [
        "# Sthira Benchmark Report",
        "",
        "> **Generated automatically from benchmark results via `make docs-numbers`.**",
        "",
        "## Methodology",
        (
            f"- **Comparison mode:** `{mode}` (all methods evaluated with "
            f"`num_workers={cfg.get('num_workers', 2)}`, "
            f"`time_limit_s={cfg.get('time_limit_s', 8.0)}`)."
        ),
        (
            f"- **Sizes:** {cfg.get('sizes')}, **Profiles:** {cfg.get('profiles')}, "
            f"**Chains per cell:** {cfg.get('n_chains')} × {cfg.get('n_events')} events."
        ),
        "- **Uncertainty:** Medians with 1,000-resample bootstrap 95% confidence intervals.",
        "- **Independent validator:** Every returned plan is verified outside CP-SAT.",
        "",
        "## Results by Size, Profile, and Method",
        "",
        (
            "| Size | Profile | Method | Succ / Total | Invalid Ret | Moved Med [95% CI] | "
            "Moved p95 | Soft Gap % (med) | Time p50 (s) | Time p95 (s) |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for c in summary["cells"]:
        ci_str = (
            f"{c['moved_med']} [{c['moved_ci'][0]}, {c['moved_ci'][1]}]"
            if c["moved_med"] is not None
            else "—"
        )
        p95_str = f"{c['moved_p95']}" if c["moved_p95"] is not None else "—"
        gap_str = f"{c['soft_gap_pct_med']}%" if c["soft_gap_pct_med"] is not None else "—"
        lines.append(
            f"| {c['n_guests']} | {c['profile']} | `{c['method']}` | "
            f"{c['successes']} / {c['events']} | {c['invalid_returned']} | "
            f"{ci_str} | {p95_str} | {gap_str} | {c['time_p50_s']} | {c['time_p95_s']} |"
        )

    if summary.get("n800"):
        lines.extend([
            "",
            "## 800-Guest Static Scaling (Longer Time Limit)",
            "",
            (
                "| Seed | Status | Solve Time (s) | First Feasible (s) | "
                "Objective | Violations |"
            ),
            "| --- | --- | --- | --- | --- | --- |",
        ])
        for r in summary["n800"]:
            lines.append(
                f"| {r['seed']} | {r['status']} | {r['solve_time_s']} | "
                f"{r['first_feasible_time_s']} | {r['objective_value']} | {r['violations']} |"
            )

    fails = summary.get("failures", [])
    lines.extend(["", "## Failure Cases and Weaknesses", ""])
    if fails:
        by_method: dict[str, int] = {}
        for f in fails:
            by_method[str(f["method"])] = by_method.get(str(f["method"]), 0) + 1
        lines.append(
            f"- Total failed/timed-out method runs: **{len(fails)}** (breakdown: {by_method})."
        )
        for f in fails[:10]:
            lines.append(
                f"  - `n={f.get('n_guests')}`, `{f.get('profile')}`, "
                f"seed={f.get('seed')}, step={f.get('step')}, "
                f"method=`{f.get('method')}`, status=`{f.get('status')}`"
            )
    else:
        lines.append("- No failures recorded in this run.")

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Analyze benchmark JSON and update docs/BENCHMARK.md"
    )
    parser.add_argument("--in", dest="in_path", type=Path, required=True)
    parser.add_argument("--update-doc", type=Path, default=Path("docs/BENCHMARK.md"))
    args = parser.parse_args(argv)
    data = json.loads(args.in_path.read_text(encoding="utf-8"))
    summary = build_summary(data)
    md = render_markdown(summary)
    args.update_doc.write_text(md, encoding="utf-8")
    summary_path = args.in_path.with_name(args.in_path.stem + "_summary.json")
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Updated {args.update_doc} and {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
