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
from harness.tools.mcp import connect_mcp
from harness.tools.registry import all_tools, read_only_specs
from harness.types import AgentState, Plan, VerifyReport
from harness.verify import geometry, numeric
from harness.verify.critic import grade
from harness.verify.gate import decide


def _worker_prompt(session: Any, state: AgentState, item_text: str) -> str:
    params_block = ""
    if state.index.parameters:
        lines = []
        for cat, items in state.index.parameters.items():
            if not items:
                continue
            sample = ", ".join(
                (f"{x.get('label')}=" if x.get("label") else "")
                + f"{x.get('value')}{(' ' + x['unit']) if x.get('unit') else ''}"
                for x in items[:8]
            )
            lines.append(f"- {cat}: {sample}")
        if lines:
            params_block = "## Extracted engineering parameters\n" + "\n".join(lines) + "\n\n"
    mcp_reg = getattr(session, "mcp_registry", None)
    mcp_block = (mcp_reg.prompt_section().lstrip() + "\n\n") if mcp_reg and mcp_reg.prompt_section() else ""
    return (
        f"## Task\n{session.instruction}\n\n"
        f"## Output contract\n{state.contract.as_text()}\n\n"
        f"{params_block}"
        f"{mcp_block}"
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
    recommendations = []
    ok = True
    for report in reports:
        if not report.ok:
            ok = False
            defects.extend(report.defects or ([report.raw] if report.raw else []))
            recommendations.extend(getattr(report, "recommendations", []) or [])
    merged = VerifyReport(
        ok=ok and critic.ok,
        score=critic.score,
        defects=defects,
        checks=[c for r in reports for c in r.checks],
        recommendations=list(dict.fromkeys(recommendations)),
        raw=critic.raw,
    )
    state.last_report = merged
    state.notes.set("checks", merged.as_text())
    budget.note_score(merged.score)
    tracker = getattr(session, "tracker", None)
    if tracker is not None:
        tracker.log_event(
            tool="verify",
            outcome="ok" if merged.ok else "error",
            score=merged.score,
            checks=[c.to_dict() for c in merged.checks],
            note="; ".join(merged.defects[:3]),
        )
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

    mcp = await connect_mcp(session)
    mcp_tools = mcp.tool_specs(base_tool_count=len(tools))
    if mcp_tools:
        session.mcp_registry = mcp
        tools = tools + mcp_tools
        read_tools = read_tools + [t for t in mcp_tools if t.read_only]
        notes.append(
            "findings",
            f"MCP servers connected ({mcp.mode} mode, {len(mcp.tools)} tools):\n{mcp.catalog_summary()}",
        )
        await session.log(
            f"mcp mode={mcp.mode} servers={len(mcp.servers)} tools={len(mcp.tools)}"
        )

    await session.log(f"model={llm.model} effort={llm.effort}")

    index = await index_project(session, llm, notes)
    await session.log(f"indexed {len(index.files)} files")

    contract = await extract_contract(
        session, index, llm, notes, run_role, read_tools, budget.plan_until()
    )
    playbook = await route(session, index, llm, notes)
    await session.log(f"discipline={playbook.discipline}")

    try:
        import os

        from monitoring.tracker import RunTracker

        task_id = str((getattr(session, "task", None) or {}).get("id") or os.environ.get("TASK_ID") or "task")
        config_id = os.environ.get("CONFIG_ID", "default")
        session.tracker = RunTracker(
            task_id=task_id,
            config_id=config_id,
            model=llm.model,
            discipline=playbook.discipline,
        )
        session.tracker.log_event(tool="intake", outcome="ok", note=f"indexed={len(index.files)} discipline={playbook.discipline}")
    except Exception:
        pass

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
    tracker = getattr(session, "tracker", None)
    if tracker is not None:
        final_score = state.last_report.score if state.last_report is not None else None
        final_ok = bool(state.last_report.ok) if state.last_report is not None else True
        tracker.log_event(
            tool="finalize",
            outcome="ok" if final_ok else "error",
            tokens_in=budget.tokens_in,
            tokens_out=budget.tokens_out,
            score=final_score,
            note=(state.summary or "")[:300],
        )
    return state.summary or session.final_message or "(completed)"
