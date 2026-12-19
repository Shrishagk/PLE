"""Sandbox tools that act in the task container via taskbridge."""

from __future__ import annotations

import json
from typing import Any

import taskbridge

from harness.llm import clip
from harness.tools.schema import ToolSpec


async def bash(session: Any, args: dict[str, Any]) -> str:
    result = await session.exec(args["command"])
    return clip(f"exit code {result['exit_code']}\n{result['output']}")


async def read_file(session: Any, args: dict[str, Any]) -> str:
    return clip((await session.read_file(args["path"])).decode("utf-8", "replace"))


async def write_file(session: Any, args: dict[str, Any]) -> str:
    size = await session.write_file(args["path"], args["content"])
    return f"wrote {size} bytes to {args['path']}"


def builtin_tools() -> list[ToolSpec]:
    return [
        ToolSpec(
            "bash",
            "Run a bash command (120 s limit) and return its exit code and output.",
            {"command": "string"},
            bash,
            read_only=False,
        ),
        ToolSpec(
            "read_file",
            "Read a text file.",
            {"path": "string"},
            read_file,
            read_only=True,
        ),
        ToolSpec(
            "write_file",
            "Create or overwrite a file; parent folders are created.",
            {"path": "string", "content": "string"},
            write_file,
            read_only=False,
        ),
    ]


def parse_arguments(fn: dict[str, Any]) -> dict[str, Any] | str:
    """Canonicalize tool arguments. Returns an error string on failure."""
    try:
        args = json.loads(fn.get("arguments") or "{}")
        if not isinstance(args, dict):
            raise TypeError("not a JSON object")
        fn["arguments"] = json.dumps(args, allow_nan=False)
        return args
    except (TypeError, ValueError) as exc:
        fn["arguments"] = "{}"
        return (
            f"error: the arguments are not a JSON object ({exc}); send the call again"
        )


async def run_named(session: Any, specs: list[ToolSpec], fn: dict[str, Any]) -> str:
    name = fn["name"]
    parsed = parse_arguments(fn)
    if isinstance(parsed, str):
        return parsed
    for spec in specs:
        if spec.name == name:
            try:
                return await spec.handler(session, parsed)
            except (taskbridge.TaskError, taskbridge.MCPError, KeyError, ValueError) as exc:
                return f"error: {type(exc).__name__}: {exc}"
    return f"error: there is no tool named {name}"
