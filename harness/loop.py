"""Main agent execution loop: intake → plan → act → verify → gate."""

from __future__ import annotations

from typing import Any

from harness.control.compute import Budget
from harness.control.context import NotesFile, conversation
from harness.control.planner import make_plan, ordered_items, replan
from harness.intake.contract import extract_contract
from harness.intake.indexer import index_project
from harness.intake.router import route
from harness.llm import LLMClient
from harness.prompts import WORKER_SYSTEM
from harness.runtime import run_role
from harness.tools.registry import all_tools, read_only_specs
from harness.types import AgentState, Plan, VerifyReport
from harness.verify import geometry, numeric
from harness.verify.critic import grade
from harness.verify.gate import decide


def _worker_prompt(session: Any, state: AgentState, item_text: str) -> str:
    return (
        f"## Task\n{session.instruction}\n\n"
        f"## Output contract\n{state.contract.as_text()}\n\n"
        f"## Playbook\n{state.playbook.as_text()}\n\n"
        f"## Plan\n{state.plan.as_text()}\n\n"
        f"## Notes\n{state.notes.render(6000)}\n\n"
        f"## Current work item\n{item_text}\n\n"
        "Complete this work item. Write deliverables to disk as you go. "
        "When the item is done, reply with a short summary and key results."
    )


async def _checkpoint(session: Any, state: AgentState, label: str) -> None:
    state.notes.append("findings", f"checkpoint: {label}")
    await state.notes.persist(session)
    await session.log(f"checkpoint: {label}")


async def _verify(session, state, llm, tools, budget) -> VerifyReport:
    reports = []
    for runner, name in ((numeric.run, "numeric"), (geometry.run, "geometry")):
        try:
            reports.append(await runner(session, state, llm, state.notes))
        except Exception as exc:  # a teammate checker must not abort the task
            await session.log(f"{name} check error: {type(exc).__name__}: {exc}")
    critic = await grade(
        session, state, llm, read_only_specs(tools), budget.check_until(), run_role
    )
    reports.append(critic)
    defects = []
    ok = True
    for report in reports:
        if not report.ok:
            ok = False
            defects.extend(report.defects or ([report.raw] if report.raw else []))
    merged = VerifyReport(
        ok=ok and critic.ok,
        score=critic.score,
        defects=defects,
        checks=[c for r in reports for c in r.checks],
        raw=critic.raw,
    )
    state.last_report = merged
    state.notes.set("checks", merged.as_text())
    budget.note_score(merged.score)
    await state.notes.persist(session)
    return merged


async def solve(session: Any) -> str:
    """Entry used by serve.py / taskbridge. Always returns a summary string."""
    budget = Budget.from_session(session)
    session.budget = budget
    llm = LLMClient(session)
    notes = NotesFile()
    tools = all_tools()
    read_tools = read_only_specs(tools)

    await session.log(f"model={llm.model} effort={llm.effort}")

    index = await index_project(session, llm, notes)
    await session.log(f"indexed {len(index.files)} files")

    contract = await extract_contract(
        session, index, llm, notes, run_role, read_tools, budget.plan_until()
    )
    playbook = await route(session, index, llm, notes)
    await session.log(f"discipline={playbook.discipline}")

    state = AgentState(
        index=index,
        contract=contract,
        playbook=playbook,
        plan=Plan(),
        notes=notes,
    )
    state.plan = await make_plan(
        session, llm, state, read_tools, budget.plan_until(), run_role
    )
    await session.log(f"plan items={len(state.plan.items)}")

    work = conversation(
        WORKER_SYSTEM.format(workdir=session.workdir),
        _worker_prompt(session, state, "Execute the plan in order."),
    )

    for item in ordered_items(state.plan):
        if not budget.time_for(session, budget.work_until()):
            await session.log("time reserve: stopping remaining work items")
            break
        item.status = "in_progress"
        effort = budget.pick(item, state.last_report)
        await session.log(f"work item {item.id}: {item.title} ({effort.label})")
        work.append({
            "role": "user",
            "content": (
                f"Work on this item next:\n{item.as_text()}\n"
                "When it is done, summarize what you wrote to disk."
            ),
        })
        summary = await run_role(
            session,
            llm,
            work,
            tools,
            budget.work_until(),
            final=True,
            notes=notes,
            max_turns=effort.max_tool_turns,
        )
        state.summary = summary or state.summary
        item.status = "done"
        await _checkpoint(session, state, f"item {item.id}")

        report = await _verify(session, state, llm, tools, budget)
        await session.log(f"verify: {'PASS' if report.ok else report.as_text()[:500]}")
        retries = effort.retries
        while (
            not report.ok
            and budget.allows_retry(session, retries, report)
        ):
            retries -= 1
            work.append({
                "role": "user",
                "content": (
                    "Verification found these defects:\n"
                    f"{report.as_text()}\n\nFix them, then summarize."
                ),
            })
            summary = await run_role(
                session,
                llm,
                work,
                tools,
                budget.work_until(),
                final=True,
                notes=notes,
                max_turns=effort.max_tool_turns,
            )
            state.summary = summary or state.summary
            await _checkpoint(session, state, f"revise {item.id}")
            report = await _verify(session, state, llm, tools, budget)

    rounds = 0
    while True:
        verdict = decide(state, budget, session, state.last_report)
        await session.log(f"gate: finalize={verdict.finalize} ({verdict.reason})")
        if verdict.finalize or rounds >= budget.max_fix_rounds:
            break
        if not budget.time_for(session, budget.reserve_sec):
            break
        rounds += 1
        defects = "\n".join(verdict.items) or (
            state.last_report.as_text() if state.last_report else "incomplete"
        )
        await replan(
            session, llm, state, defects, read_tools, budget.plan_until(), run_role
        )
        work.append({
            "role": "user",
            "content": (
                "A reviewer still found gaps:\n"
                f"{defects}\n\nFix every gap. Write files, then summarize."
            ),
        })
        summary = await run_role(
            session,
            llm,
            work,
            tools,
            budget.reserve_sec,
            final=True,
            notes=notes,
        )
        state.summary = summary or state.summary
        await _checkpoint(session, state, f"gate round {rounds}")
        await _verify(session, state, llm, tools, budget)

    notes.set("summary", state.summary or session.final_message)
    await notes.persist(session)
    return state.summary or session.final_message or "(completed)"
