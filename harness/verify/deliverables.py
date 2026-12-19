"""Deliverables check (Member 4): every file the output contract names must exist, be non-empty and open.

Works on the TASK container through the session (session.exec / session.read_file), because that is where the
agent's files live. Interface matches the other verify modules:  async run(session, state, llm=None, notes=None).
"""

from __future__ import annotations

import io
import posixpath
from typing import Any

from harness.types import Check, VerifyReport

MAX_OPEN_BYTES = 10_000_000  # the relay's read limit


def _quote(path: str) -> str:
    return "'" + path.replace("'", "'\\''") + "'"


def resolve(path: str, workdir: str) -> str:
    """Contract paths may be absolute or relative to the task workdir."""
    return path if path.startswith("/") else posixpath.join(workdir or "/", path)


def _open_xlsx(data: bytes) -> None:
    import openpyxl
    openpyxl.load_workbook(io.BytesIO(data))


def _open_docx(data: bytes) -> None:
    import docx
    docx.Document(io.BytesIO(data))


def _open_pdf(data: bytes) -> None:
    if not data.startswith(b"%PDF"):
        raise ValueError("not a PDF header")


OPENERS = {".xlsx": _open_xlsx, ".xlsm": _open_xlsx, ".docx": _open_docx, ".pdf": _open_pdf}


async def file_size(session: Any, path: str) -> int | None:
    """Size in bytes, or None if the file does not exist."""
    res = await session.exec(f"[ -f {_quote(path)} ] && stat -c %s {_quote(path)}", timeout_sec=30)
    out = (res.get("output") or "").strip().splitlines()
    if res.get("exit_code") == 0 and out and out[-1].strip().isdigit():
        return int(out[-1].strip())
    return None


async def check_paths(session: Any, paths: list[str], workdir: str) -> list[str]:
    defects: list[str] = []
    for raw in paths:
        full = resolve(raw, workdir)
        size = await file_size(session, full)
        if size is None:
            defects.append(f"missing deliverable: {raw}")
            continue
        if size == 0:
            defects.append(f"empty deliverable: {raw}")
            continue
        opener = OPENERS.get(posixpath.splitext(full)[1].lower())
        if opener is None:
            continue
        if size > MAX_OPEN_BYTES:
            continue  # too big to open through the relay; existence is enough
        try:
            opener(await session.read_file(full))
        except Exception as exc:  # corrupt or unreadable
            defects.append(f"cannot open {raw}: {type(exc).__name__}")
    return defects


async def run(session: Any, state: Any, llm=None, notes=None) -> VerifyReport:
    paths = [d.path for d in state.contract.deliverables]
    if not paths:
        return VerifyReport(
            ok=True, score=1.0,
            checks=[Check("deliverables", True, "contract names no files; nothing to check")],
        )
    defects = await check_paths(session, paths, session.workdir)
    ok = not defects
    return VerifyReport(
        ok=ok,
        score=1.0 if ok else 0.0,
        defects=defects,
        checks=[Check("deliverables", ok, "; ".join(defects) or f"{len(paths)} file(s) present and readable")],
    )
