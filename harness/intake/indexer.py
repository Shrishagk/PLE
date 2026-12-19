"""Project indexer with structured parsing, parameter extraction, and /tmp caching."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from harness.intake.extractor import extract_parameters, merge_parameters
from harness.intake.parsers import parse_file
from harness.types import FileRecord, ProjectIndex

IGNORE_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "proc", "sys", "dev"}
CACHE_DIR = Path(os.environ.get("PLE_CACHE_DIR", tempfile.gettempdir())) / "ple_index_cache"

LIST_CMD = (
    "find . -xdev \\( -path './proc' -o -path './sys' -o -path './dev' "
    "-o -path './.git' -o -path './__pycache__' \\) -prune "
    "-o -type f -printf '%s\\t%p\\n' 2>/dev/null | head -n 400"
)

KIND_MAP = {
    ".pdf": "pdf",
    ".dxf": "dxf",
    ".dwg": "dwg",
    ".ifc": "ifc",
    ".xlsx": "xlsx",
    ".xlsm": "xlsx",
    ".xls": "xls",
    ".csv": "csv",
    ".tsv": "csv",
    ".docx": "docx",
    ".doc": "doc",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".tif": "image",
    ".tiff": "image",
    ".bmp": "image",
    ".svg": "image",
    ".txt": "text",
    ".md": "text",
    ".json": "json",
    ".xml": "xml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".py": "code",
}

CATEGORY_MAP = {
    "pdf": "document",
    "dxf": "drawing",
    "dwg": "drawing",
    "ifc": "bim",
    "xlsx": "spreadsheet",
    "xls": "spreadsheet",
    "csv": "spreadsheet",
    "docx": "specification",
    "doc": "specification",
    "image": "drawing",
    "text": "document",
    "json": "data",
    "xml": "data",
    "yaml": "data",
    "code": "code",
}


def classify_kind(path: str) -> str:
    ext = Path(path).suffix.lower()
    return KIND_MAP.get(ext, "other")


def _file_cache_key(path: Path) -> str:
    stat = path.stat()
    raw = f"{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _load_cache(key: str) -> dict[str, Any] | None:
    cfile = CACHE_DIR / f"{key}.json"
    if not cfile.is_file():
        return None
    try:
        return json.loads(cfile.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _save_cache(key: str, data: dict[str, Any]) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / f"{key}.json").write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


def index_directory(
    root: str | Path,
    *,
    parse_contents: bool = True,
    use_cache: bool = True,
    max_files: int = 400,
) -> ProjectIndex:
    """Walk a local project folder, parse supported documents, and extract parameters."""
    root_path = Path(root).resolve()
    files: list[FileRecord] = []
    agg_params: dict[str, list[dict[str, Any]]] = {}
    unparsed: list[str] = []
    kind_counts: Counter[str] = Counter()
    listing_lines: list[str] = []

    if not root_path.exists():
        return ProjectIndex(workdir=str(root_path), unparsed_files=[])

    count = 0
    for dirpath, dirnames, filenames in os.walk(root_path):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
        for fname in sorted(filenames):
            if count >= max_files:
                break
            fpath = Path(dirpath) / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            count += 1
            rel = str(fpath.relative_to(root_path)).replace("\\", "/")
            try:
                size = fpath.stat().st_size
            except OSError:
                size = 0
            kind = classify_kind(rel)
            kind_counts[kind] += 1
            listing_lines.append(f"{size}\t./{rel}")

            rec = FileRecord(
                path=rel,
                kind=kind,
                size=size,
                category=CATEGORY_MAP.get(kind, "other"),
                parse_status="listed",
            )

            if parse_contents:
                cached = None
                cache_key = ""
                if use_cache:
                    try:
                        cache_key = _file_cache_key(fpath)
                        cached = _load_cache(cache_key)
                    except OSError:
                        cached = None
                if cached is not None:
                    parsed = cached
                else:
                    parsed = parse_file(fpath)
                    if use_cache and cache_key:
                        _save_cache(cache_key, parsed)

                rec.summary = parsed.get("summary", "")
                rec.page_count = int(parsed.get("page_count") or 0)
                rec.sheet_count = int(parsed.get("sheet_count") or 0)
                if parsed.get("category") and parsed["category"] != "other":
                    rec.category = parsed["category"]
                rec.metadata = parsed.get("metadata") or {}
                if parsed.get("ok"):
                    rec.parse_status = "parsed"
                    txt = parsed.get("text") or ""
                    if txt:
                        params = extract_parameters(txt, source=rel)
                        rec.extracted_params = params
                        merge_parameters(agg_params, params)
                else:
                    rec.parse_status = "unparsed"
                    rec.metadata["error"] = parsed.get("error", "")
                    unparsed.append(rel)

            files.append(rec)
        if count >= max_files:
            break

    stats = {
        "total_files": len(files),
        "parsed_files": sum(1 for f in files if f.parse_status == "parsed"),
        "unparsed_files": len(unparsed),
        "total_bytes": sum(f.size for f in files),
        "by_kind": dict(kind_counts),
        "parameter_counts": {k: len(v) for k, v in agg_params.items()},
    }
    return ProjectIndex(
        workdir=str(root_path),
        files=files,
        raw_listing="\n".join(listing_lines),
        parameters=agg_params,
        unparsed_files=unparsed,
        summary_stats=stats,
    )


async def _parse_remote_snippet(session: Any, rel_path: str) -> dict[str, Any]:
    """Best-effort metadata extraction inside the remote task container via python3."""
    safe_path = json.dumps(rel_path)
    script = f"""
import json, os, pathlib
p = pathlib.Path({safe_path})
ext = p.suffix.lower()
out = {{"ok": False, "summary": f"{{ext}} ({{p.stat().st_size}} B)", "page_count": 0, "sheet_count": 0, "text": "", "metadata": {{}}}}
try:
    if ext == ".pdf":
        try:
            import fitz
            d = fitz.open(str(p))
            txt = "\\n".join(d[i].get_text("text") or "" for i in range(min(len(d), 15)))
            out = {{"ok": True, "summary": f"PDF, {{len(d)}}p", "page_count": len(d), "sheet_count": 0, "text": txt[:12000], "metadata": {{"backend": "pymupdf"}}}}
        except Exception as e:
            out["summary"] = f"PDF ({{p.stat().st_size}} B, {{e.__class__.__name__}})"
    elif ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
        sheets = list(wb.sheetnames)
        lines = []
        for s in sheets[:5]:
            ws = wb[s]
            lines.append(f"Sheet {{s}}:")
            for idx, r in enumerate(ws.iter_rows(values_only=True)):
                if idx >= 15: break
                vals = ["" if v is None else str(v) for v in r[:12]]
                if any(vals): lines.append(" | ".join(vals))
        wb.close()
        out = {{"ok": True, "summary": f"XLSX, {{len(sheets)}}sh: {{', '.join(sheets[:5])}}", "page_count": 0, "sheet_count": len(sheets), "text": "\\n".join(lines)[:12000], "metadata": {{"sheets": sheets}}}}
    elif ext == ".docx":
        import docx
        d = docx.Document(str(p))
        txt = "\\n".join(x.text for x in d.paragraphs[:120] if x.text.strip())
        out = {{"ok": True, "summary": f"DOCX, {{len(d.paragraphs)}} paras, {{len(d.tables)}} tables", "page_count": 0, "sheet_count": 0, "text": txt[:12000], "metadata": {{}}}}
    elif ext == ".ifc":
        raw = p.read_text(encoding="utf-8", errors="replace")
        import re
        sch = re.search(r"FILE_SCHEMA\\s*\\(\\s*\\(\\s*'([^']+)'", raw[:3000])
        out = {{"ok": True, "summary": f"IFC {{sch.group(1) if sch else 'UNKNOWN'}}", "page_count": 0, "sheet_count": 0, "text": raw[:4000], "metadata": {{"schema": sch.group(1) if sch else "UNKNOWN"}}}}
    elif ext in (".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".dxf"):
        txt = p.read_text(encoding="utf-8", errors="replace")[:12000]
        out = {{"ok": True, "summary": f"{{ext.lstrip('.').upper()}}, {{p.stat().st_size}} B", "page_count": 0, "sheet_count": 0, "text": txt, "metadata": {{}}}}
except Exception as exc:
    out["error"] = f"{{type(exc).__name__}}: {{exc}}"
print(json.dumps(out))
"""
    try:
        res = await session.exec(f"python3 - <<'PYEOF'\n{script}\nPYEOF")
        raw = (res.get("output") or "").strip().splitlines()
        if raw:
            return json.loads(raw[-1])
    except Exception:
        pass
    return {}


async def index_project(
    session: Any,
    llm=None,
    notes=None,
    *,
    parse_remote_limit: int = 30,
) -> ProjectIndex:
    """Index a project inside the task container via `session`."""
    # If the workdir exists locally (e.g., unit test or in-process run), use local parser.
    workdir = getattr(session, "workdir", "") or ""
    if workdir and os.path.isdir(workdir) and not hasattr(session, "ws"):
        index = index_directory(workdir)
        if notes is not None:
            notes.set(
                "findings",
                f"Indexed {len(index.files)} files ({index.summary_stats.get('parsed_files', 0)} parsed) under {workdir}",
            )
        return index

    result = await session.exec(LIST_CMD)
    listing = result.get("output") or ""
    files: list[FileRecord] = []
    agg_params: dict[str, list[dict[str, Any]]] = {}
    unparsed: list[str] = []
    kind_counts: Counter[str] = Counter()

    parsed_budget = parse_remote_limit
    for line in listing.splitlines():
        if "\t" not in line:
            continue
        size_s, path = line.split("\t", 1)
        try:
            size = int(size_s)
        except ValueError:
            size = 0
        clean = path.strip()
        kind = classify_kind(clean)
        kind_counts[kind] += 1
        rec = FileRecord(
            path=clean,
            kind=kind,
            size=size,
            category=CATEGORY_MAP.get(kind, "other"),
            parse_status="listed",
        )
        if (
            parsed_budget > 0
            and size <= 25_000_000
            and kind in ("pdf", "xlsx", "docx", "ifc", "dxf", "csv", "text", "json")
        ):
            parsed_budget -= 1
            parsed = await _parse_remote_snippet(session, clean)
            if parsed:
                rec.summary = parsed.get("summary", "")
                rec.page_count = int(parsed.get("page_count") or 0)
                rec.sheet_count = int(parsed.get("sheet_count") or 0)
                rec.metadata = parsed.get("metadata") or {}
                if parsed.get("ok"):
                    rec.parse_status = "parsed"
                    txt = parsed.get("text") or ""
                    if txt:
                        params = extract_parameters(txt, source=clean)
                        rec.extracted_params = params
                        merge_parameters(agg_params, params)
                else:
                    rec.parse_status = "unparsed"
                    unparsed.append(clean)
        files.append(rec)

    stats = {
        "total_files": len(files),
        "parsed_files": sum(1 for f in files if f.parse_status == "parsed"),
        "unparsed_files": len(unparsed),
        "total_bytes": sum(f.size for f in files),
        "by_kind": dict(kind_counts),
        "parameter_counts": {k: len(v) for k, v in agg_params.items()},
    }
    index = ProjectIndex(
        workdir=workdir,
        files=files,
        raw_listing=listing,
        parameters=agg_params,
        unparsed_files=unparsed,
        summary_stats=stats,
    )
    if notes is not None:
        notes.set(
            "findings",
            f"Indexed {len(files)} files ({stats['parsed_files']} parsed) under {workdir}",
        )
        if agg_params.get("codes"):
            codes = ", ".join(c["value"] for c in agg_params["codes"][:12])
            notes.append("findings", f"Detected codes/standards: {codes}")
    return index
