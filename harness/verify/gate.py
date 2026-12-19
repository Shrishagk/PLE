"""Done gate: finalize only when checks pass or the budget is spent."""

from __future__ import annotations

from typing import Any

from harness.control.compute import Budget
from harness.types import AgentState, GateVerdict, VerifyReport


def decide(state: AgentState, budget: Budget, session: Any, report: VerifyReport | None) -> GateVerdict:
    finalize, reason = budget.should_finalize(session, report)
    if finalize:
        return GateVerdict(finalize=True, reason=reason)
    if report is None:
        return GateVerdict(finalize=False, reason="no report yet")
    if report.ok:
        return GateVerdict(finalize=True, reason="checks passed")
    return GateVerdict(
        finalize=False,
        reason="defects remain",
        items=report.defects[:12],
    )
