"""Conversation history, persistent notes, and compaction."""

from __future__ import annotations

import json
import os
from typing import Any

from harness.llm import clip, shorten_tool_results

NOTES_PATH = os.environ.get("NOTES_PATH", "/tmp/ple_notes.md")
KEEP_RECENT_TURNS = int(os.environ.get("KEEP_RECENT_TURNS", "12"))
COMPACT_CHARS = int(os.environ.get("COMPACT_CHARS", "120000"))
NOTES_LIMIT = 40_000


class NotesFile:
    """Durable working memory. The agent must be able to continue from this alone."""

    def __init__(self) -> None:
        self.sections: dict[str, str] = {
            "contract": "",
            "plan": "",
            "findings": "",
            "assumptions": "",
            "open_questions": "",
            "checks": "",
            "summary": "",
        }

    def set(self, key: str, value: str) -> None:
        self.sections[key] = value.strip()

    def append(self, key: str, value: str) -> None:
        value = value.strip()
        if not value:
            return
        prev = self.sections.get(key, "").rstrip()
        self.sections[key] = f"{prev}\n{value}".strip() if prev else value

    def render(self, limit: int = NOTES_LIMIT) -> str:
        parts = ["# Agent notes"]
        for key, value in self.sections.items():
            if not value:
                continue
            parts.append(f"## {key.replace('_', ' ').title()}\n{value}")
        text = "\n\n".join(parts)
        return text if len(text) <= limit else text[:limit] + "\n[... notes truncated]"

    async def persist(self, session: Any) -> None:
        try:
            await session.write_file(NOTES_PATH, self.render())
        except Exception as exc:  # evaluator path issues must not kill the run
            await session.log(f"notes persist failed: {type(exc).__name__}: {exc}")


def conversation(system: str, user: str) -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def estimate_chars(messages: list[dict[str, Any]]) -> int:
    total = 0
    for m in messages:
        content = m.get("content")
        if isinstance(content, str):
            total += len(content)
        else:
            total += len(json.dumps(m, default=str))
    return total


def compact(messages: list[dict[str, Any]], notes: NotesFile | None = None) -> bool:
    """Shrink history while keeping system, first user, and recent turns.

    Tool results are truncated first. If still over COMPACT_CHARS, older
    assistant/tool pairs are dropped and replaced by a notes excerpt.
    """
    if estimate_chars(messages) <= COMPACT_CHARS:
        return False
    changed = shorten_tool_results(messages)
    if estimate_chars(messages) <= COMPACT_CHARS:
        return changed
    if len(messages) <= 4:
        return changed
    head = messages[:2]
    tail_n = min(KEEP_RECENT_TURNS, max(2, len(messages) - 2))
    tail = messages[-tail_n:]
    dropped = len(messages) - 2 - tail_n
    excerpt = notes.render(8000) if notes else "(see files and the current work item)"
    bridge = {
        "role": "user",
        "content": (
            f"Earlier turns ({dropped} messages) were compacted. Continue from "
            f"these notes and the remaining history:\n{excerpt}"
        ),
    }
    messages[:] = head + [bridge] + tail
    return True


def clip_tool_message(content: str) -> str:
    return clip(content)
