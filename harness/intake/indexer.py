"""Project indexer. Replace `index_project` with structured PDF/DXF/IFC/XLSX parsing."""

from __future__ import annotations

from typing import Any

from harness.types import FileRecord, ProjectIndex

LIST_CMD = (
    "find . -xdev \\( -path './proc' -o -path './sys' -o -path './dev' \\) -prune "
    "-o -type f -printf '%s\\t%p\\n' 2>/dev/null | head -n 400"
)


def _kind(path: str) -> str:
    lower = path.lower()
    for ext, kind in (
        (".pdf", "pdf"),
        (".dxf", "dxf"),
        (".dwg", "dwg"),
        (".ifc", "ifc"),
        (".xlsx", "xlsx"),
        (".xls", "xls"),
        (".csv", "csv"),
        (".png", "image"),
        (".jpg", "image"),
        (".jpeg", "image"),
        (".tif", "image"),
        (".txt", "text"),
        (".md", "text"),
        (".json", "text"),
        (".xml", "text"),
        (".py", "text"),
    ):
        if lower.endswith(ext):
            return kind
    return "other"


async def index_project(session: Any, llm=None, notes=None) -> ProjectIndex:
    result = await session.exec(LIST_CMD)
    listing = result.get("output") or ""
    files: list[FileRecord] = []
    for line in listing.splitlines():
        if "\t" not in line:
            continue
        size_s, path = line.split("\t", 1)
        try:
            size = int(size_s)
        except ValueError:
            size = 0
        files.append(FileRecord(path=path.strip(), kind=_kind(path), size=size))
    index = ProjectIndex(workdir=session.workdir, files=files, raw_listing=listing)
    if notes is not None:
        notes.set("findings", f"Indexed {len(files)} files under {session.workdir}")
    return index
