"""Generate PNG plots from benchmark results JSON."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd


def generate_plots(in_path: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = json.loads(in_path.read_text(encoding="utf-8"))
    df = pd.DataFrame(data.get("rows", []))
    pareto_df = pd.DataFrame(data.get("pareto", []))

    if not pareto_df.empty:
        ok_p = pareto_df[pareto_df["success"]]
        if not ok_p.empty:
            grp = ok_p.groupby("lambda_move")[["guests_moved", "soft_score"]].median().reset_index()
            fig, ax = plt.subplots(figsize=(6.8, 4.2))
            ax.plot(grp["guests_moved"], grp["soft_score"], marker="o")
            for _, row in grp.iterrows():
                ax.annotate(
                    f"λ={row['lambda_move']}",
                    (row["guests_moved"], row["soft_score"]),
                    textcoords="offset points",
                    xytext=(5, 4),
                    fontsize=8,
                )
            ax.set_xlabel("Median guests moved")
            ax.set_ylabel("Median soft score")
            ax.set_title("Quality vs Moves Pareto Sweep (repair_lns)")
            ax.grid(True, alpha=0.3)
            fig.tight_layout()
            fig.savefig(out_dir / "pareto_quality_vs_moves.png", dpi=150)
            plt.close(fig)

    if not df.empty:
        # Guests moved by method at max size
        max_n = int(df["n_guests"].max())
        sub = df[(df["n_guests"] == max_n) & df["success"]]
        if not sub.empty:
            piv = sub.groupby(["profile", "method"])["guests_moved"].median().unstack(0)
            fig, ax = plt.subplots(figsize=(8, 4.5))
            piv.plot(kind="bar", ax=ax)
            ax.set_ylabel("Median guests moved")
            ax.set_title(f"Guests Moved by Method (n={max_n})")
            ax.grid(True, axis="y", alpha=0.3)
            fig.tight_layout()
            fig.savefig(out_dir / "guests_moved_by_method.png", dpi=150)
            plt.close(fig)

        # Latency p50 by size for repair_lns vs full_resolve_hint
        sub_l = df[df["method"].isin(["repair_lns", "repair_full_hint", "full_resolve_hint"])]
        if not sub_l.empty:
            piv_l = sub_l.groupby(["n_guests", "method"])["solve_time_s"].median().unstack()
            fig, ax = plt.subplots(figsize=(7, 4.2))
            piv_l.plot(marker="o", ax=ax)
            ax.set_xlabel("Guests (n)")
            ax.set_ylabel("Median latency (s)")
            ax.set_title("Repair Latency vs Guest Count (num_workers=2)")
            ax.grid(True, alpha=0.3)
            fig.tight_layout()
            fig.savefig(out_dir / "latency_by_size.png", dpi=150)
            plt.close(fig)

        # Soft-score drift over 5-event tight chain at n=400
        sub_d = df[
            (df["n_guests"] == max_n)
            & (df["profile"] == "tight")
            & df["success"]
            & (df["ref_soft_score"].notna())
            & (df["ref_soft_score"] > 0)
            & (df["method"].isin(["repair_lns", "repair_full_hint", "full_resolve_hint"]))
        ].copy()
        if not sub_d.empty:
            sub_d["soft_gap_pct"] = (
                100.0 * (sub_d["ref_soft_score"] - sub_d["soft_score"]) / sub_d["ref_soft_score"]
            )
            piv_d = sub_d.groupby(["step", "method"])["soft_gap_pct"].median().unstack()
            fig, ax = plt.subplots(figsize=(7, 4.2))
            piv_d.plot(marker="o", ax=ax)
            ax.set_xlabel("Sequential event index (step)")
            ax.set_ylabel("Median soft-score gap (%)")
            ax.set_title(f"Soft-Score Drift Across Sequential Repairs (n={max_n}, tight)")
            ax.set_xticks(sorted(sub_d["step"].unique()))
            ax.grid(True, alpha=0.3)
            fig.tight_layout()
            fig.savefig(out_dir / "soft_score_drift.png", dpi=150)
            plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate benchmark PNG plots")
    parser.add_argument("--in", dest="in_path", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, default=Path("results"))
    args = parser.parse_args(argv)
    generate_plots(args.in_path, args.out_dir)
    print(f"Generated plots in {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
