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
from harness.tools.schema import ToolSpec


async def _tool_build_xlsx(session: Any, args: dict[str, Any]) -> str:
    sheets = json.loads(args["sheets_json"]) if isinstance(args["sheets_json"], str) else list(args["sheets_json"])
    res = build_xlsx(str(args["output_path"]), sheets, title=str(args.get("title") or ""))
    return json.dumps(res.to_dict())


async def _tool_build_report(session: Any, args: dict[str, Any]) -> str:
    out_path = str(args["output_path"])
    title = str(args["title"])
    sections = json.loads(args["sections_json"]) if isinstance(args["sections_json"], str) else list(args["sections_json"])
    fmt = out_path.lower().rsplit(".", 1)[-1] if "." in out_path else "md"
    if fmt == "docx":
        res = build_docx_report(out_path, title, sections)
    elif fmt == "pdf":
        res = build_pdf_report(out_path, title, sections)
    else:
        res = build_markdown_report(out_path, title, sections)
    return json.dumps(res.to_dict())


async def _tool_build_ifc4(session: Any, args: dict[str, Any]) -> str:
    elements = json.loads(args["elements_json"]) if isinstance(args["elements_json"], str) else list(args["elements_json"])
    res = build_ifc4(
        str(args["output_path"]),
        elements,
        project_name=str(args.get("project_name") or "PLE Project"),
    )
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
