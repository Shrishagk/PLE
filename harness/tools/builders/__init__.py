"""Deliverable file builders: XLSX, Markdown/DOCX/PDF reports, and IFC4 BIM models."""

from __future__ import annotations

import json
from typing import Any

from harness.tools.builders.ifc_builder import build_ifc4
from harness.tools.builders.report_builder import (
    build_docx_report,
    build_markdown_report,
    build_pdf_report,
)
from harness.tools.builders.xlsx_builder import build_xlsx
from harness.tools.remote import commit_written_file, open_for_write, rewrite_result_path
from harness.tools.schema import ToolSpec
from harness.types import ToolResult


async def _tool_build_xlsx(session: Any, args: dict[str, Any]) -> str:
    sheets = json.loads(args["sheets_json"]) if isinstance(args["sheets_json"], str) else list(args["sheets_json"])
    req_path = str(args["output_path"])
    try:
        async with open_for_write(session, req_path) as (local_path, display_path, is_remote):
            res = build_xlsx(local_path, sheets, title=str(args.get("title") or ""))
            if res.ok and is_remote:
                written = await commit_written_file(session, local_path, display_path)
                rewrite_result_path(res, display_path, size_bytes=written)
            elif res.ok:
                rewrite_result_path(res, display_path)
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        res = ToolResult(ok=False, tool="build_xlsx", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(res.to_dict())


async def _tool_build_report(session: Any, args: dict[str, Any]) -> str:
    req_path = str(args["output_path"])
    title = str(args["title"])
    sections = json.loads(args["sections_json"]) if isinstance(args["sections_json"], str) else list(args["sections_json"])
    fmt = req_path.lower().rsplit(".", 1)[-1] if "." in req_path else "md"
    try:
        async with open_for_write(session, req_path) as (local_path, display_path, is_remote):
            if fmt == "docx":
                res = build_docx_report(local_path, title, sections)
            elif fmt == "pdf":
                res = build_pdf_report(local_path, title, sections)
            else:
                res = build_markdown_report(local_path, title, sections)
            if res.ok and is_remote:
                written = await commit_written_file(session, local_path, display_path)
                rewrite_result_path(res, display_path, size_bytes=written)
            elif res.ok:
                rewrite_result_path(res, display_path)
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        res = ToolResult(ok=False, tool="build_report", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(res.to_dict())


async def _tool_build_ifc4(session: Any, args: dict[str, Any]) -> str:
    elements = json.loads(args["elements_json"]) if isinstance(args["elements_json"], str) else list(args["elements_json"])
    req_path = str(args["output_path"])
    try:
        async with open_for_write(session, req_path) as (local_path, display_path, is_remote):
            res = build_ifc4(
                local_path,
                elements,
                project_name=str(args.get("project_name") or "PLE Project"),
            )
            if res.ok and is_remote:
                written = await commit_written_file(session, local_path, display_path)
                rewrite_result_path(res, display_path, size_bytes=written)
            elif res.ok:
                rewrite_result_path(res, display_path)
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        res = ToolResult(ok=False, tool="build_ifc4", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(res.to_dict())


TOOLS: list[ToolSpec] = [
    ToolSpec(
        "build_xlsx",
        "Create a formatted Excel (.xlsx) workbook with live formulas.",
        {"output_path": "string", "sheets_json": "string", "title": "string"},
        _tool_build_xlsx,
        read_only=False,
    ),
    ToolSpec(
        "build_report",
        "Generate an engineering report/memo in .md, .docx, or .pdf format.",
        {"output_path": "string", "title": "string", "sections_json": "string"},
        _tool_build_report,
        read_only=False,
    ),
    ToolSpec(
        "build_ifc4",
        "Create a schema-valid IFC4 BIM file with 3D box elements and properties.",
        {"output_path": "string", "elements_json": "string", "project_name": "string"},
        _tool_build_ifc4,
        read_only=False,
    ),
]

__all__ = [
    "TOOLS",
    "build_docx_report",
    "build_ifc4",
    "build_markdown_report",
    "build_pdf_report",
    "build_xlsx",
]
