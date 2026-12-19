"""Generate reproducible evaluation figures from JSONL run logs.

Figures produced:
1. score_vs_cost.(svg|png)     — score vs mean cost per task + scaling curve with plateau marker
2. failure_breakdown.(svg|png) — stacked bar chart of F1–F10 failures by discipline
3. model_comparison.(svg|png)  — side-by-side mean score and token cost per model/config

Usage:
    python eval/make_figures.py --logs docs/logs/ --out docs/figures/
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from monitoring.tracker import FAILURE_TAXONOMY, load_jsonl_logs, summarize_logs


def _pareto_frontier(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Return non-dominated (cost, score) points (lower cost, higher score)."""
    sorted_pts = sorted(points, key=lambda p: (p[0], -p[1]))
    frontier: list[tuple[float, float]] = []
    best_score = -1.0
    for cost, score in sorted_pts:
        if score > best_score:
            frontier.append((cost, score))
            best_score = score
    return frontier


def _detect_plateau_idx(costs: list[float], scores: list[float], eps: float = 0.02) -> int | None:
    if len(scores) < 2:
        return None
    order = sorted(range(len(costs)), key=lambda i: costs[i])
    ordered_scores = [scores[i] for i in order]
    for i in range(1, len(ordered_scores)):
        if ordered_scores[i] - ordered_scores[i - 1] < eps:
            return order[i]
    return None


def make_score_vs_cost(summary: dict[str, Any], out_dir: Path) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    configs = summary.get("configs") or []
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), constrained_layout=True)

    # Panel A: Pareto scatter (config x model)
    ax = axes[0]
    if configs:
        costs = [c["mean_cost_usd"] for c in configs]
        scores = [c["mean_score"] for c in configs]
        labels = [f"{c['config_id']}\n({c['model'].split('/')[-1]})" for c in configs]
        ax.scatter(costs, scores, s=80, color="#1F4E79", zorder=3)
        for x, y, lbl in zip(costs, scores, labels):
            ax.annotate(lbl, (x, y), textcoords="offset points", xytext=(6, 4), fontsize=7)
        pf = _pareto_frontier(list(zip(costs, scores)))
        if len(pf) >= 2:
            ax.plot([p[0] for p in pf], [p[1] for p in pf], "--", color="#D9534F", label="Pareto frontier")
            ax.legend(fontsize=8)
    ax.set_title("Score vs Mean Cost per Task")
    ax.set_xlabel("Mean Cost per Task (USD)")
    ax.set_ylabel("Mean Score (0.0 – 1.0)")
    ax.set_ylim(0.0, 1.05)
    ax.grid(True, linestyle=":", alpha=0.6)

    # Panel B: Compute scaling curve (mean tokens vs mean score)
    ax2 = axes[1]
    if configs:
        toks = [c["mean_tokens"] for c in configs]
        scores = [c["mean_score"] for c in configs]
        order = sorted(range(len(toks)), key=lambda i: toks[i])
        ax2.plot([toks[i] for i in order], [scores[i] for i in order], "-o", color="#2E8B57")
        p_idx = _detect_plateau_idx(toks, scores)
        if p_idx is not None:
            ax2.axvline(toks[p_idx], color="#E67E22", linestyle="--", label="Plateau")
            ax2.legend(fontsize=8)
    ax2.set_title("Compute Scaling (Tokens vs Score)")
    ax2.set_xlabel("Mean Total Tokens / Task")
    ax2.set_ylabel("Mean Score (0.0 – 1.0)")
    ax2.set_ylim(0.0, 1.05)
    ax2.grid(True, linestyle=":", alpha=0.6)

    written: list[Path] = []
    for ext in ("svg", "png"):
        path = out_dir / f"score_vs_cost.{ext}"
        fig.savefig(path, dpi=150)
        written.append(path)
    plt.close(fig)
    return written


def make_failure_breakdown(summary: dict[str, Any], out_dir: Path) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fbd = summary.get("failure_by_discipline") or {}
    disciplines = sorted(fbd.keys()) or ["structural", "civil", "electrical", "mechanical"]
    codes = sorted(
        {c for counts in fbd.values() for c in counts.keys()},
        key=lambda x: int(x[1:]) if x[1:].isdigit() else 99,
    )
    palette = plt.cm.tab10.colors

    fig, ax = plt.subplots(figsize=(9, 4.8), constrained_layout=True)
    bottoms = [0] * len(disciplines)
    for idx, code in enumerate(codes):
        vals = [int((fbd.get(d) or {}).get(code, 0)) for d in disciplines]
        if sum(vals) == 0:
            continue
        label = f"{code}: {FAILURE_TAXONOMY.get(code, 'Other')}"
        ax.bar(disciplines, vals, bottom=bottoms, label=label, color=palette[idx % len(palette)])
        bottoms = [b + v for b, v in zip(bottoms, vals)]

    ax.set_title("Failure Breakdown by Discipline (F1–F10)")
    ax.set_xlabel("Engineering Discipline")
    ax.set_ylabel("Failed Tasks")
    if codes:
        ax.legend(fontsize=7, bbox_to_anchor=(1.02, 1), loc="upper left")
    ax.grid(axis="y", linestyle=":", alpha=0.6)

    written: list[Path] = []
    for ext in ("svg", "png"):
        path = out_dir / f"failure_breakdown.{ext}"
        fig.savefig(path, dpi=150)
        written.append(path)
    plt.close(fig)
    return written


def make_model_comparison(summary: dict[str, Any], out_dir: Path) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    configs = summary.get("configs") or []
    fig, ax1 = plt.subplots(figsize=(9, 4.6), constrained_layout=True)
    if configs:
        labels = [f"{c['config_id']}\n{c['model'].split('/')[-1]}" for c in configs]
        x = np.arange(len(labels))
        width = 0.36
        scores = [c["mean_score"] for c in configs]
        costs = [c["mean_cost_usd"] for c in configs]

        bars1 = ax1.bar(x - width / 2, scores, width, label="Mean Score", color="#1F4E79")
        ax1.set_ylabel("Mean Score (0.0 – 1.0)", color="#1F4E79")
        ax1.set_ylim(0.0, 1.05)
        ax1.set_xticks(x)
        ax1.set_xticklabels(labels, fontsize=8)
        ax1.bar_label(bars1, fmt="%.2f", fontsize=7, padding=2)

        ax2 = ax1.twinx()
        bars2 = ax2.bar(x + width / 2, costs, width, label="Mean Cost (USD)", color="#D9534F")
        ax2.set_ylabel("Mean Cost / Task (USD)", color="#D9534F")
        ax2.bar_label(bars2, fmt="$%.3f", fontsize=7, padding=2)

        lines1, lbls1 = ax1.get_legend_handles_labels()
        lines2, lbls2 = ax2.get_legend_handles_labels()
        ax1.legend(lines1 + lines2, lbls1 + lbls2, loc="upper left", fontsize=8)

    ax1.set_title("Model & Configuration Comparison")
    ax1.grid(axis="y", linestyle=":", alpha=0.5)

    written: list[Path] = []
    for ext in ("svg", "png"):
        path = out_dir / f"model_comparison.{ext}"
        fig.savefig(path, dpi=150)
        written.append(path)
    plt.close(fig)
    return written


def generate_all_figures(summary: dict[str, Any], out_dir: str | Path) -> list[Path]:
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    files.extend(make_score_vs_cost(summary, target))
    files.extend(make_failure_breakdown(summary, target))
    files.extend(make_model_comparison(summary, target))
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate PLE evaluation figures from JSONL logs.")
    parser.add_argument("--logs", nargs="+", required=True, help="JSONL log files or directories")
    parser.add_argument("--out", default="docs/figures", help="Output directory for figures")
    args = parser.parse_args(argv)

    events = load_jsonl_logs(args.logs)
    summary = summarize_logs(events)
    written = generate_all_figures(summary, args.out)
    for f in written:
        print(f"wrote {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
