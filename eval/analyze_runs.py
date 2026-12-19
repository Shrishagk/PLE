"""Analyze JSONL evaluation logs and generate a failure breakdown report.

Usage:
    python eval/analyze_runs.py docs/logs/ --out docs/failure_analysis.md
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from monitoring.tracker import FAILURE_TAXONOMY, load_jsonl_logs, summarize_logs


def render_markdown(summary: dict) -> str:
    lines = ["# Evaluation & Failure Analysis Report", ""]
    lines.append(f"Total events: **{summary['total_events']}** | Task runs: **{summary['total_task_runs']}**")
    lines.append("")
    lines.append("## Configuration / Model Summary")
    lines.append("")
    lines.append("| Config | Model | Tasks | Mean Score | Pass Rate | Mean Cost (USD) | Mean Tokens | Mean Runtime (s) |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for c in summary["configs"]:
        lines.append(
            f"| {c['config_id']} | {c['model']} | {c['n_tasks']} | "
            f"{c['mean_score']:.3f} | {c['pass_rate']*100:.1f}% | "
            f"${c['mean_cost_usd']:.4f} | {c['mean_tokens']:.0f} | {c['mean_runtime_s']:.1f} |"
        )
    lines.append("")
    lines.append("## Failure Breakdown (F1–F10)")
    lines.append("")
    overall = Counter()
    for disc, counts in summary["failure_by_discipline"].items():
        for code, n in counts.items():
            overall[code] += n
    if not overall:
        lines.append("No failed tasks recorded in the provided logs.")
    else:
        lines.append("| Code | Category | Count |")
        lines.append("|---|---|---:|")
        for code in sorted(FAILURE_TAXONOMY):
            if overall[code]:
                lines.append(f"| {code} | {FAILURE_TAXONOMY[code]} | {overall[code]} |")
    lines.append("")
    if summary["failed_tasks"]:
        lines.append("## Failed Tasks Detail")
        lines.append("")
        lines.append("| Config | Model | Task | Discipline | Score | Code | Reason |")
        lines.append("|---|---|---|---|---:|---|---|")
        for ft in summary["failed_tasks"][:100]:
            sc = "n/a" if ft["score"] is None else f"{ft['score']:.2f}"
            lines.append(
                f"| {ft['config_id']} | {ft['model']} | {ft['task_id']} | "
                f"{ft['discipline']} | {sc} | {ft['failure_code']} | {ft['failure_label']} |"
            )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze PLE JSONL run logs.")
    parser.add_argument("logs", nargs="+", help="JSONL files or directories")
    parser.add_argument("--out", default="", help="Optional Markdown report output path")
    parser.add_argument("--json-out", default="", help="Optional JSON summary output path")
    args = parser.parse_args(argv)

    events = load_jsonl_logs(args.logs)
    summary = summarize_logs(events)
    md = render_markdown(summary)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(md, encoding="utf-8")
    else:
        print(md)
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
