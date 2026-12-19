"""Split an output contract into ordered work items; re-plan on failed checks."""

from __future__ import annotations

import json
import re
from typing import Any

from harness.control.context import conversation
from harness.prompts import PLANNER_SYSTEM, REPLAN_USER
from harness.types import Plan, WorkItem

JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)
JSON_OBJECT = re.compile(r"\{.*\}", re.S)


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)]


def parse_plan(text: str) -> Plan:
    """Read a Plan from model JSON, or a single catch-all item from prose."""
    blob = None
    m = JSON_BLOCK.search(text or "")
    if m:
        blob = m.group(1)
    else:
        m = JSON_OBJECT.search(text or "")
        if m:
            blob = m.group(0)
    if blob:
        try:
            data = json.loads(blob)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            items = []
            raw_items = data.get("items") or data.get("steps") or []
            if isinstance(raw_items, list):
                for i, raw in enumerate(raw_items, 1):
                    if not isinstance(raw, dict):
                        continue
                    ident = str(raw.get("id") or i)
                    items.append(
                        WorkItem(
                            id=ident,
                            title=str(raw.get("title") or raw.get("name") or f"step {ident}"),
                            goal=str(raw.get("goal") or raw.get("description") or ""),
                            depends_on=_as_list(raw.get("depends_on") or raw.get("depends")),
                            done_when=str(raw.get("done_when") or raw.get("verify") or ""),
                        )
                    )
            deliverables = []
            for d in data.get("deliverables") or []:
                if isinstance(d, dict):
                    deliverables.append({k: str(v) for k, v in d.items()})
                elif isinstance(d, str):
                    deliverables.append({"path": d})
            if items:
                return Plan(
                    items=items,
                    deliverables=deliverables,
                    raw=text,
                    discipline=str(data.get("discipline") or ""),
                )
    return Plan(
        items=[
            WorkItem(
                id="1",
                title="Complete the task",
                goal="Produce every deliverable the task asks for and self-check it.",
                done_when="Required files exist, parse, and match the prompt.",
            )
        ],
        raw=text or "",
    )


def ordered_items(plan: Plan) -> list[WorkItem]:
    """Stable topological order; cycles fall back to original order."""
    by_id = {i.id: i for i in plan.items}
    pending = set(by_id)
    out: list[WorkItem] = []
    while pending:
        ready = [
            i
            for i in plan.items
            if i.id in pending and all(d not in pending for d in i.depends_on if d in by_id)
        ]
        if not ready:
            out.extend(by_id[i] for i in list(pending))
            break
        for item in ready:
            out.append(item)
            pending.remove(item.id)
    return out


async def make_plan(session, llm, state, tools, until: float, run_role) -> Plan:
    """Ask the model for a structured plan, then parse it."""
    user = (
        f"## Task\n{session.instruction}\n\n"
        f"## Project files\n{state.index.as_text()}\n\n"
        f"## Output contract\n{state.contract.as_text()}\n\n"
        f"## Playbook\n{state.playbook.as_text()}\n\n"
        "Reply with JSON only, using this shape:\n"
        '{"discipline":"...", "deliverables":[{"path":"...","format":"...","checks":"..."}],'
        ' "items":[{"id":"1","title":"...","goal":"...","depends_on":[],"done_when":"..."}]}'
    )
    system = PLANNER_SYSTEM.format(workdir=session.workdir)
    messages = conversation(system, user)
    text = await run_role(session, llm, messages, tools, until, final=False)
    plan = parse_plan(text or "")
    state.notes.set("plan", plan.as_text())
    await state.notes.persist(session)
    return plan


async def replan(session, llm, state, defects: str, tools, until: float, run_role) -> Plan:
    """Insert or reopen work items that address verifier defects."""
    user = REPLAN_USER.format(
        task=session.instruction,
        plan=state.plan.as_text(),
        defects=defects,
    )
    system = PLANNER_SYSTEM.format(workdir=session.workdir)
    messages = conversation(system, user)
    text = await run_role(session, llm, messages, tools, until, final=False)
    new_plan = parse_plan(text or "")
    if new_plan.items:
        state.plan = new_plan
        state.notes.set("plan", new_plan.as_text())
        await state.notes.persist(session)
    return state.plan
