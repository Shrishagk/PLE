"""Shared model tool-calling loop used by planner, worker, and verifier."""

from __future__ import annotations

import asyncio
from typing import Any

import openai

from harness.control.context import compact
from harness.llm import LLMClient, RETRY_WAITS
from harness.prompts import CONTINUE_CUT, CONTINUE_EMPTY, WRAP_UP
from harness.tools.builtin import run_named
from harness.tools.schema import ToolSpec

MAX_NUDGES = 3


async def run_role(
    session: Any,
    llm: LLMClient,
    messages: list[dict[str, Any]],
    tools: list[ToolSpec],
    until: float,
    *,
    final: bool = False,
    notes=None,
    max_turns: int = 80,
) -> str:
    """Call the model, dispatch tools, repeat until a text answer or wrap-up."""
    schemas = [t.schema() for t in tools]
    nudges, head, waits = 0, "", iter(RETRY_WAITS)
    turns = 0
    while turns < max_turns:
        turns += 1
        compact(messages, notes)
        left = session.time_left()
        wrap_up = left is not None and left < until
        if wrap_up and messages[-1:] != [WRAP_UP]:
            messages.append(dict(WRAP_UP))
        if left is None:
            timeout = None
        elif wrap_up:
            timeout = min(240.0, left)
        else:
            timeout = max(1.0, left - until)
        try:
            reply = await llm.complete(
                messages,
                schemas or None,
                tool_choice="none" if wrap_up else "auto",
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            if wrap_up:
                return head
            continue
        except openai.APIError as exc:
            if await llm.recover(messages, exc, waits, until):
                continue
            raise
        waits = iter(RETRY_WAITS)
        message = reply.choices[0].message
        cut = reply.choices[0].finish_reason == "length"
        text = head + (message.content or "")
        if final and text:
            session.final_message = text
        turn = message.model_dump(exclude_none=True)
        if wrap_up or not message.tool_calls:
            turn.pop("tool_calls", None)
            if message.content:
                messages.append(turn)
            if wrap_up or (message.content and not cut) or nudges == MAX_NUDGES:
                return text
            nudges, head = nudges + 1, text
            messages.append({
                "role": "user",
                "content": CONTINUE_CUT if cut else CONTINUE_EMPTY,
            })
            continue
        nudges, head = 0, ""
        messages.append(turn)
        for call in turn["tool_calls"]:
            await session.log(
                f"{call['function']['name']} {call['function']['arguments'][:200]}"
            )
            content = await run_named(session, tools, call["function"])
            messages.append(
                {"role": "tool", "tool_call_id": call["id"], "content": content}
            )
        if left is not None:
            remain = session.time_left()
            if remain is not None:
                messages[-1]["content"] += (
                    f"\n[{int((remain - until) // 60)} minutes left for this step]"
                )
    return head or session.final_message
