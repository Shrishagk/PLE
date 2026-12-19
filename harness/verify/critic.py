"""Rubric critic in a fresh context with contract-aware scoring and recommendations."""

from __future__ import annotations

import json
import re
from typing import Any

from harness.control.context import conversation
from harness.prompts import VERIFIER_SYSTEM
from harness.types import AgentState, Check, OutputContract, VerifyReport

PASS = re.compile(r"^\s*[\*_]*PASS[\*_]*\.?\s*$", re.I)
JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def build_rubric(contract: OutputContract) -> list[str]:
    """Derive a concise checklist rubric from the task's OutputContract."""
    items: list[str] = []
    for d in contract.deliverables:
        req = f" ({d.requirements})" if d.requirements else ""
        items.append(f"Deliverable `{d.path}` exists, parses as {d.format or d.kind}, and is complete{req}.")
    for q in contract.quantities[:8]:
        items.append(f"Quantity verified with correct units and provenance: {q}")
    for c in contract.constraints[:8]:
        items.append(f"Constraint satisfied: {c}")
    for code in contract.codes[:6]:
        items.append(f"Code/standard reference consistent with: {code}")
    if contract.units:
        items.append(f"Consistent unit system: {contract.units}")
    if not items:
        items.append("All deliverables requested by the task prompt exist, parse, and contain accurate results.")
    return items


def parse_verdict(text: str) -> VerifyReport:
    """Parse critic reply: PASS, JSON rubric verdict, or numbered list of defects."""
    body = (text or "").strip()
    if not body or PASS.match(body.splitlines()[0] if body else ""):
        if not body or body.strip("*_. \r\n\t").upper() in ("", "PASS"):
            return VerifyReport(ok=True, score=1.0, raw=body or "PASS")

    # Optional structured JSON response
    jm = JSON_BLOCK.search(body)
    if jm:
        try:
            data = json.loads(jm.group(1))
            if isinstance(data, dict) and "ok" in data:
                ok = bool(data["ok"])
                score = float(data.get("score", 1.0 if ok else 0.0))
                defects = [str(d) for d in (data.get("defects") or [])]
                recs = [str(r) for r in (data.get("recommendations") or [])]
                checks = [Check("critic", ok, "; ".join(defects)[:500] or "PASS", "info" if ok else "error")]
                return VerifyReport(ok=ok, score=score, defects=defects, checks=checks, recommendations=recs, raw=body)
        except (ValueError, json.JSONDecodeError):
            pass

    defects: list[str] = []
    recs: list[str] = []
    in_recs = False
    for line in body.splitlines():
        clean = line.strip()
        if not clean:
            continue
        if re.match(r"^(?:recommendations?|fixes?|next steps?)\s*:?$", clean, re.I):
            in_recs = True
            continue
        stripped = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", clean).strip()
        if not stripped:
            continue
        if in_recs:
            recs.append(stripped)
        else:
            defects.append(stripped)
    if not defects and body:
        defects = [body]
    return VerifyReport(
        ok=False,
        score=0.0,
        defects=defects,
        checks=[Check("critic", False, body[:500], "error")],
        recommendations=recs,
        raw=body,
    )


async def grade(session: Any, state: AgentState, llm, tools, until: float, run_role) -> VerifyReport:
    rubric = "\n".join(f"- {r}" for r in build_rubric(state.contract))
    review = (
        f"## Task\n{session.instruction}\n\n"
        f"## Contract\n{state.contract.as_text()}\n\n"
        f"## Rubric\n{rubric}\n\n"
        f"## Plan\n{state.plan.as_text()}\n\n"
        f"## Engineer's summary\n{state.summary or '(none)'}"
    )
    messages = conversation(VERIFIER_SYSTEM.format(workdir=session.workdir), review)
    text = await run_role(session, llm, messages, tools, until, final=False)
    return parse_verdict(text or "")
