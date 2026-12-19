"""Excel/CSV and Word document structured readers."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from harness.types import ToolResult


def read_spreadsheet(
    path: str | Path,
    *,
    sheet_name: str | None = None,
    max_rows: int = 200,
    data_only: bool = True,
) -> ToolResult:
    """Read structured rows and sheet metadata from .xlsx, .xlsm, .xls, or .csv."""
    p = Path(path)
    if not p.is_file():
        return ToolResult(ok=False, tool="read_spreadsheet", error=f"File not found: {p}")
    ext = p.suffix.lower()
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        try:
            with p.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                rows = [r for i, r in enumerate(csv.reader(fh, delimiter=delim)) if i < max_rows]
            return ToolResult(
                ok=True,
                tool="read_spreadsheet",
                data={"sheets": ["CSV"], "active_sheet": "CSV", "rows": rows, "row_count": len(rows)},
            )
        except Exception as exc:
            return ToolResult(ok=False, tool="read_spreadsheet", error=f"{type(exc).__name__}: {exc}")
    if ext in (".xlsx", ".xlsm"):
        try:
            import openpyxl

            wb = openpyxl.load_workbook(str(p), read_only=True, data_only=data_only)
            try:
                sheets = list(wb.sheetnames)
                target = sheet_name if sheet_name in sheets else (sheets[0] if sheets else None)
                rows: list[list[Any]] = []
                formulas_found = 0
                if target:
                    ws = wb[target]
                    for i, row in enumerate(ws.iter_rows(values_only=True)):
                        if i >= max_rows:
                            break
                        vals = [v if isinstance(v, (int, float, bool, str)) or v is None else str(v) for v in row]
                        if not data_only:
                            formulas_found += sum(1 for v in vals if isinstance(v, str) and v.startswith("="))
                        rows.append(vals)
            finally:
                wb.close()
            return ToolResult(
                ok=True,
                tool="read_spreadsheet",
                data={
                    "sheets": sheets,
                    "active_sheet": target,
                    "rows": rows,
                    "row_count": len(rows),
                    "data_only": data_only,
                    "formulas_found": formulas_found,
                },
            )
        except ImportError:
            return ToolResult(ok=False, tool="read_spreadsheet", error="openpyxl not installed")
        except Exception as exc:
            return ToolResult(ok=False, tool="read_spreadsheet", error=f"{type(exc).__name__}: {exc}")
    if ext == ".xls":
        try:
            import xlrd

            wb = xlrd.open_workbook(str(p))
            sheets = wb.sheet_names()
            target = sheet_name if sheet_name in sheets else (sheets[0] if sheets else None)
            rows = []
            if target:
                sh = wb.sheet_by_name(target)
                for r in range(min(sh.nrows, max_rows)):
                    rows.append([sh.cell_value(r, c) for c in range(sh.ncols)])
            return ToolResult(
                ok=True,
                tool="read_spreadsheet",
                data={"sheets": sheets, "active_sheet": target, "rows": rows, "row_count": len(rows)},
            )
        except ImportError:
            return ToolResult(ok=False, tool="read_spreadsheet", error="xlrd not installed")
        except Exception as exc:
            return ToolResult(ok=False, tool="read_spreadsheet", error=f"{type(exc).__name__}: {exc}")
    return ToolResult(ok=False, tool="read_spreadsheet", error=f"Unsupported spreadsheet extension: {ext}")


def read_docx(path: str | Path, *, max_paragraphs: int = 300, max_tables: int = 30) -> ToolResult:
    """Read structured paragraphs and tables from a Word (.docx) document."""
    p = Path(path)
    if not p.is_file():
        return ToolResult(ok=False, tool="read_docx", error=f"File not found: {p}")
    try:
        import docx

        doc = docx.Document(str(p))
        paragraphs = [
            {"style": para.style.name if para.style else "", "text": para.text.strip()}
            for para in doc.paragraphs[:max_paragraphs]
            if para.text.strip()
        ]
        tables = []
        for tbl in doc.tables[:max_tables]:
            tables.append([[cell.text.strip() for cell in row.cells] for row in tbl.rows])
        return ToolResult(
            ok=True,
            tool="read_docx",
            data={
                "paragraph_count": len(paragraphs),
                "table_count": len(tables),
                "paragraphs": paragraphs,
                "tables": tables,
            },
        )
    except ImportError:
        return ToolResult(ok=False, tool="read_docx", error="python-docx not installed")
    except Exception as exc:
        return ToolResult(ok=False, tool="read_docx", error=f"{type(exc).__name__}: {exc}")
