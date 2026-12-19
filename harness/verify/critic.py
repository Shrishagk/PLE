"""Rubric critic in a fresh context. Teammates can replace `grade`."""

from __future__ import annotations

import re
from typing import Any

from harness.control.context import conversation
from harness.prompts import VERIFIER_SYSTEM
from harness.types import AgentState, Check, VerifyReport

PASS = re.compile(r"^\s*[\*_]*PASS[\*_]*\.?\s*$", re.I)


def parse_verdict(text: str) -> VerifyReport:
    body = (text or "").strip()
    if not body or PASS.match(body.splitlines()[0] if body else ""):
        if not body or body.strip("*_. \r\n\t").upper() in ("", "PASS"):
            return VerifyReport(ok=True, score=1.0, raw=body or "PASS")
    defects = []
    for line in body.splitlines():
        stripped = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip()
        if stripped:
            defects.append(stripped)
    if not defects and body:
        defects = [body]
    return VerifyReport(
        ok=False,
        score=0.0,
        defects=defects,
        checks=[Check("critic", False, body[:500])],
        raw=body,
    )


async def grade(session: Any, state: AgentState, llm, tools, until: float, run_role) -> VerifyReport:
    review = (
        f"## Task\n{session.instruction}\n\n"
        f"## Contract\n{state.contract.as_text()}\n\n"
        f"## Plan\n{state.plan.as_text()}\n\n"
        f"## Engineer's summary\n{state.summary or '(none)'}"
    )
    messages = conversation(VERIFIER_SYSTEM.format(workdir=session.workdir), review)
    text = await run_role(session, llm, messages, tools, until, final=False)
    return parse_verdict(text or "")
