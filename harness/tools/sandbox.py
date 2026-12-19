"""Safe sandbox Python/shell execution helper. Exports TOOLS."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from harness.tools.schema import ToolSpec
from harness.types import ToolResult

DEFAULT_TIMEOUT_SEC = 60
MAX_OUTPUT_CHARS = 20_000


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n[... {len(text) - limit} chars truncated ...]\n{text[-half:]}"


def run_python_local(
    code: str,
    *,
    workdir: str | Path | None = None,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
) -> ToolResult:
    """Execute Python code in a subprocess with timeout, cwd isolation, and output cap."""
    cwd = str(Path(workdir).resolve()) if workdir else tempfile.gettempdir()
    if not os.path.isdir(cwd):
        return ToolResult(ok=False, tool="run_python", error=f"Working directory does not exist: {cwd}")
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=max(1, min(int(timeout_sec), 300)),
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        ok = proc.returncode == 0
        return ToolResult(
            ok=ok,
            tool="run_python",
            data={
                "exit_code": proc.returncode,
                "stdout": _truncate(proc.stdout or ""),
                "stderr": _truncate(proc.stderr or ""),
                "cwd": cwd,
            },
            error="" if ok else _truncate((proc.stderr or f"exit code {proc.returncode}").strip(), 2000),
        )
    except subprocess.TimeoutExpired:
        return ToolResult(ok=False, tool="run_python", error=f"Execution timed out after {timeout_sec}s")
    except Exception as exc:
        return ToolResult(ok=False, tool="run_python", error=f"{type(exc).__name__}: {exc}")


async def _tool_run_python(session: Any, args: dict[str, Any]) -> str:
    code = str(args["code"])
    timeout = max(1, min(int(args.get("timeout_sec", DEFAULT_TIMEOUT_SEC)), 300))
    # Route through taskbridge session.exec inside the competition evaluator container.
    if hasattr(session, "exec"):
        escaped_cmd = f"python3 - <<'PYEOF'\n{code}\nPYEOF"
        res = await session.exec(escaped_cmd, timeout_sec=timeout)
        exit_code = int(res.get("exit_code", -1))
        output = _truncate(str(res.get("output") or ""))
        return json.dumps(
            ToolResult(
                ok=(exit_code == 0),
                tool="run_python",
                data={"exit_code": exit_code, "output": output},
                error="" if exit_code == 0 else f"exit code {exit_code}",
            ).to_dict()
        )
    workdir = getattr(session, "workdir", None)
    return json.dumps(run_python_local(code, workdir=workdir, timeout_sec=timeout).to_dict())


TOOLS: list[ToolSpec] = [
    ToolSpec(
        "run_python",
        "Execute a Python snippet inside the sandbox with timeout and structured output.",
        {"code": "string"},
        _tool_run_python,
        read_only=False,
    ),
]

__all__ = ["TOOLS", "run_python_local"]
