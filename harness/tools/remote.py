"""Task-container file transfer helpers bridging local tools to taskbridge.

In a real competition session, task files and graded deliverables live in the
separate task container, reachable only through `session.read_file`,
`session.write_file`, and `session.exec`. In local unit tests, `session` lacks
a WebSocket (`ws`) and `session.workdir` is an existing local directory.
"""

from __future__ import annotations

import base64
import json
import os
import posixpath
import re
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

import taskbridge

DEFAULT_MAX_REMOTE_BYTES = 64 << 20  # 64 MiB safety cap for 4 GB harness container
_DEFAULT_EXEC_MAX_OUTPUT = 100_000


def is_local_session(session: Any | None) -> bool:
    """Return True only when operating directly on a local test/dev directory."""
    if session is None:
        return True
    if hasattr(session, "ws"):
        return False
    workdir = getattr(session, "workdir", "") or ""
    return bool(workdir and os.path.isdir(workdir))


def resolve_remote_path(path: str, workdir: str = "") -> str:
    """Resolve a path inside the Linux task container using POSIX semantics."""
    clean = str(path)
    if posixpath.isabs(clean) or not workdir:
        return clean
    return posixpath.normpath(posixpath.join(workdir, clean))


def resolve_local_path(path: str, workdir: str = "") -> Path:
    """Resolve a path against a local workdir when relative."""
    p = Path(path)
    if p.is_absolute() or not workdir:
        return p
    return Path(workdir) / p


def _safe_temp_name(remote_path: str) -> str:
    base = posixpath.basename(remote_path.rstrip("/")) or "file"
    # Keep extension and replace path-unsafe characters.
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", base)
    return sanitized[-120:] or "file"


async def _read_large_via_exec(
    session: Any,
    remote_path: str,
    *,
    max_bytes: int = DEFAULT_MAX_REMOTE_BYTES,
) -> bytes:
    """Fallback chunked reader for files larger than the 10 MB read_file cap."""
    quoted = json.dumps(remote_path)
    size_script = (
        "import os, sys\n"
        f"p = {quoted}\n"
        "if not os.path.isfile(p):\n"
        "    print('ERR:missing')\n"
        "    sys.exit(0)\n"
        "print(os.path.getsize(p))\n"
    )
    res = await session.exec(f"python3 - <<'PYEOF'\n{size_script}\nPYEOF")
    lines = (res.get("output") or "").strip().splitlines()
    raw_size = lines[-1].strip() if lines else ""
    if raw_size == "ERR:missing" or not raw_size.isdigit():
        raise taskbridge.TaskError(f"File not found or unreadable: {remote_path}")
    total_size = int(raw_size)
    if total_size > max_bytes:
        raise taskbridge.TaskError(
            f"{remote_path} is {total_size} bytes, exceeding safety limit {max_bytes}"
        )
    # Respect limits.max_output_bytes (default 100 KB) when reading base64 via exec.
    limits = getattr(session, "limits", None) or {}
    out_cap = int(limits.get("max_output_bytes") or _DEFAULT_EXEC_MAX_OUTPUT)
    exec_chunk = max(4096, min(64 * 1024, (out_cap * 3) // 5))
    buf = bytearray()
    for offset in range(0, total_size, exec_chunk):
        chunk_script = (
            "import base64\n"
            f"with open({quoted}, 'rb') as f:\n"
            f"    f.seek({offset})\n"
            f"    data = f.read({exec_chunk})\n"
            "print(base64.b64encode(data).decode('ascii'))\n"
        )
        cres = await session.exec(f"python3 - <<'PYEOF'\n{chunk_script}\nPYEOF")
        if int(cres.get("exit_code", -1)) != 0:
            raise taskbridge.TaskError(
                f"Failed reading chunk of {remote_path} at offset {offset}: {cres.get('output', '')[:200]}"
            )
        clines = (cres.get("output") or "").strip().splitlines()
        if not clines:
            break
        buf.extend(base64.b64decode(clines[-1].strip()))
    return bytes(buf)


async def fetch_remote_bytes(
    session: Any,
    remote_path: str,
    *,
    max_bytes: int = DEFAULT_MAX_REMOTE_BYTES,
) -> bytes:
    """Read raw bytes of `remote_path` from the task container."""
    resolved = resolve_remote_path(remote_path, getattr(session, "workdir", "") or "")
    try:
        data = await session.read_file(resolved)
    except taskbridge.TaskError as exc:
        msg = str(exc).lower()
        if "10 mb" in msg or "truncated" in msg:
            data = await _read_large_via_exec(session, resolved, max_bytes=max_bytes)
        else:
            raise
    if len(data) > max_bytes:
        raise taskbridge.TaskError(
            f"{resolved} is {len(data)} bytes, exceeding safety limit {max_bytes}"
        )
    return data


async def push_remote_bytes(
    session: Any,
    remote_path: str,
    data: bytes | str,
) -> tuple[str, int]:
    """Write `data` to `remote_path` in the task container and return `(resolved_path, size)`."""
    resolved = resolve_remote_path(remote_path, getattr(session, "workdir", "") or "")
    size = await session.write_file(resolved, data)
    return resolved, int(size)


@asynccontextmanager
async def open_for_read(
    session: Any | None,
    path: str,
    *,
    max_bytes: int = DEFAULT_MAX_REMOTE_BYTES,
) -> AsyncIterator[tuple[Path, str]]:
    """Yield `(local_path_to_read, display_path)` for either local or remote sessions.

    In remote mode, fetches the file bytes from the task container into a temporary
    directory preserving the extension, and removes it on context exit.
    """
    workdir = getattr(session, "workdir", "") or ""
    if is_local_session(session):
        local_path = resolve_local_path(path, workdir)
        yield local_path, str(local_path)
        return

    resolved = resolve_remote_path(path, workdir)
    data = await fetch_remote_bytes(session, resolved, max_bytes=max_bytes)
    with tempfile.TemporaryDirectory(prefix="ple_rd_") as tmpdir:
        tmp_path = Path(tmpdir) / _safe_temp_name(resolved)
        tmp_path.write_bytes(data)
        yield tmp_path, resolved


@asynccontextmanager
async def open_for_write(
    session: Any | None,
    path: str,
) -> AsyncIterator[tuple[Path, str, bool]]:
    """Yield `(local_output_path, display_path, is_remote)` for deliverable builders.

    Callers should write their deliverable to `local_output_path`, then (if
    `is_remote` is True and building succeeded) call `commit_written_file`.
    """
    workdir = getattr(session, "workdir", "") or ""
    if is_local_session(session):
        local_path = resolve_local_path(path, workdir)
        yield local_path, str(local_path), False
        return

    resolved = resolve_remote_path(path, workdir)
    with tempfile.TemporaryDirectory(prefix="ple_wr_") as tmpdir:
        tmp_path = Path(tmpdir) / _safe_temp_name(resolved)
        yield tmp_path, resolved, True


async def commit_written_file(
    session: Any,
    local_path: Path,
    remote_path: str,
) -> int:
    """Upload a locally built deliverable file to `remote_path` in the task container."""
    data = local_path.read_bytes()
    _, size = await push_remote_bytes(session, remote_path, data)
    return size


def rewrite_result_path(result: Any, display_path: str, *, size_bytes: int | None = None) -> Any:
    """Normalize ToolResult paths/files so temp harness paths are never returned."""
    if isinstance(getattr(result, "data", None), dict):
        if "path" in result.data:
            result.data["path"] = display_path
        if size_bytes is not None:
            result.data["size_bytes"] = size_bytes
    if getattr(result, "files", None):
        result.files = [display_path]
    return result
