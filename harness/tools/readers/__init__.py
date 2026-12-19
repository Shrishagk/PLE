"""Drawing, document, spreadsheet, and BIM readers. Exports TOOLS."""

from __future__ import annotations

import json
from typing import Any

from harness.tools.readers.cad_reader import read_dxf, read_ifc
from harness.tools.readers.pdf_reader import (
    extract_pdf_callouts,
    read_pdf_text,
    render_pdf_crop,
)
from harness.tools.readers.spreadsheet_reader import read_docx, read_spreadsheet
from harness.tools.remote import open_for_read, rewrite_result_path
from harness.tools.schema import ToolSpec
from harness.types import ToolResult


async def _tool_read_pdf(session: Any, args: dict[str, Any]) -> str:
    req_path = str(args["path"])
    try:
        async with open_for_read(session, req_path) as (local_path, display_path):
            res = read_pdf_text(
                local_path,
                start_page=int(args.get("start_page", 1)),
                end_page=int(args["end_page"]) if args.get("end_page") else None,
                include_bboxes=bool(args.get("include_bboxes", False)),
            )
            rewrite_result_path(res, display_path)
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        res = ToolResult(ok=False, tool="read_pdf_text", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(res.to_dict())


async def _tool_pdf_callouts(session: Any, args: dict[str, Any]) -> str:
    req_path = str(args["path"])
    try:
        async with open_for_read(session, req_path) as (local_path, display_path):
            res = extract_pdf_callouts(local_path, page_num=int(args.get("page_num", 1)))
            rewrite_result_path(res, display_path)
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        res = ToolResult(ok=False, tool="extract_pdf_callouts", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(res.to_dict())


async def _tool_read_sheet(session: Any, args: dict[str, Any]) -> str:
    req_path = str(args["path"])
    try:
        async with open_for_read(session, req_path) as (local_path, display_path):
            res = read_spreadsheet(
                local_path,
                sheet_name=args.get("sheet_name") or None,
                max_rows=int(args.get("max_rows", 200)),
            )
            rewrite_result_path(res, display_path)
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        res = ToolResult(ok=False, tool="read_spreadsheet", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(res.to_dict())


async def _tool_read_docx(session: Any, args: dict[str, Any]) -> str:
    req_path = str(args["path"])
    try:
        async with open_for_read(session, req_path) as (local_path, display_path):
            res = read_docx(local_path)
            rewrite_result_path(res, display_path)
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        res = ToolResult(ok=False, tool="read_docx", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(res.to_dict())


async def _tool_read_dxf(session: Any, args: dict[str, Any]) -> str:
    req_path = str(args["path"])
    try:
        async with open_for_read(session, req_path) as (local_path, display_path):
            res = read_dxf(local_path)
            rewrite_result_path(res, display_path)
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        res = ToolResult(ok=False, tool="read_dxf", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(res.to_dict())


async def _tool_read_ifc(session: Any, args: dict[str, Any]) -> str:
    req_path = str(args["path"])
    try:
        async with open_for_read(session, req_path) as (local_path, display_path):
            res = read_ifc(local_path)
            rewrite_result_path(res, display_path)
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        res = ToolResult(ok=False, tool="read_ifc", error=f"{type(exc).__name__}: {exc}")
    return json.dumps(res.to_dict())


TOOLS: list[ToolSpec] = [
    ToolSpec(
        "read_pdf",
        "Extract text and metadata from a PDF page range.",
        {"path": "string", "start_page": "integer", "end_page": "integer"},
        _tool_read_pdf,
        read_only=True,
    ),
    ToolSpec(
        "extract_pdf_callouts",
        "Extract engineering callouts and bounding boxes from a drawing PDF page.",
        {"path": "string", "page_num": "integer"},
        _tool_pdf_callouts,
        read_only=True,
    ),
    ToolSpec(
        "read_spreadsheet",
        "Read structured rows and sheet names from XLSX, XLS, or CSV.",
        {"path": "string", "sheet_name": "string"},
        _tool_read_sheet,
        read_only=True,
    ),
    ToolSpec(
        "read_docx",
        "Read paragraphs and tables from a Word (.docx) document.",
        {"path": "string"},
        _tool_read_docx,
        read_only=True,
    ),
    ToolSpec(
        "read_dxf",
        "Read DXF CAD drawing layers, entity counts, and annotations.",
        {"path": "string"},
        _tool_read_dxf,
        read_only=True,
    ),
    ToolSpec(
        "read_ifc",
        "Read IFC4 BIM schema, entity counts, and element inventory.",
        {"path": "string"},
        _tool_read_ifc,
        read_only=True,
    ),
]

__all__ = [
    "TOOLS",
    "extract_pdf_callouts",
    "read_docx",
    "read_dxf",
    "read_ifc",
    "read_pdf_text",
    "read_spreadsheet",
    "render_pdf_crop",
]
