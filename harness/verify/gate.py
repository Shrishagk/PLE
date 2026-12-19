"""Done gate: finalize only when contract/checks pass or budget is spent."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from harness.control.compute import Budget
from harness.types import AgentState, GateVerdict, VerifyReport


def _missing_local_deliverables(state: AgentState, session: Any) -> list[str]:
    """Quick filesystem check preventing premature exit on local runs."""
    workdir = getattr(session, "workdir", "") or ""
    if not workdir or hasattr(session, "ws") or not os.path.isdir(workdir):
        return []
    missing: list[str] = []
    for d in state.contract.deliverables:
        if not d.required:
            continue
        p = Path(d.path) if Path(d.path).is_absolute() else Path(workdir) / d.path
        if not p.is_file() or p.stat().st_size == 0:
            missing.append(f"Missing or empty deliverable: {d.path}")
    return missing


def decide(
    state: AgentState,
    budget: Budget,
    session: Any,
    report: VerifyReport | None,
    *,
    min_score: float = 0.0,
) -> GateVerdict:
    # Always respect hard budget/time/plateau bounds so the task never hangs.
    finalize, reason = budget.should_finalize(session, report)
    if finalize and reason != "checks passed":
        return GateVerdict(finalize=True, reason=reason)

    missing = _missing_local_deliverables(state, session)
    if missing:
        return GateVerdict(
            finalize=False,
            reason="missing deliverables",
            items=missing[:12],
        )

    if finalize:
        if report is not None and min_score > 0.0 and report.score < min_score:
            return GateVerdict(
                finalize=False,
                reason=f"score {report.score:.2f} below threshold {min_score:.2f}",
                items=report.defects[:12] or ["Improve deliverable quality to meet rubric threshold."],
            )
        return GateVerdict(finalize=True, reason=reason)

    if report is None:
        return GateVerdict(finalize=False, reason="no report yet")
    if report.ok and report.score >= min_score:
        return GateVerdict(finalize=True, reason="checks passed")
    return GateVerdict(
        finalize=False,
        reason="defects remain",
        items=(report.defects + report.recommendations)[:12],
    )
