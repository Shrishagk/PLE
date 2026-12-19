"""Numeric checks. Teammates replace `run` with unit, recompute, and provenance audits."""

from __future__ import annotations

from typing import Any

from harness.types import Check, VerifyReport


async def run(session: Any, state: Any, llm=None, notes=None) -> VerifyReport:
    """Default: no independent numbers yet; defer to the critic."""
    return VerifyReport(
        ok=True,
        score=1.0,
        checks=[Check("numeric", True, "no dedicated numeric checker loaded")],
    )
