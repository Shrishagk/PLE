"""Geometry checks. Teammates replace `run` with IFC schema, clash, and grid checks."""

from __future__ import annotations

from typing import Any

from harness.types import Check, VerifyReport


async def run(session: Any, state: Any, llm=None, notes=None) -> VerifyReport:
    return VerifyReport(
        ok=True,
        score=1.0,
        checks=[Check("geometry", True, "no dedicated geometry checker loaded")],
    )
