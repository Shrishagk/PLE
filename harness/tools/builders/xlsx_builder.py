"""Styled Excel (.xlsx) workbook builder with formula support and validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.types import ToolResult


def build_xlsx(
    output_path: str | Path,
    sheets: list[dict[str, Any]],
    *,
    title: str = "",
) -> ToolResult:
    """Create a formatted Excel workbook from a list of sheet specs.

    Each sheet dict supports:
      - name: str
      - headers: list[str]
      - rows: list[list[Any]]  (values starting with '=' are written as formulas)
      - column_widths: dict[str, float] (optional)
      - notes: list[str] (optional footer rows)
    """
    out = Path(output_path)
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        wb = openpyxl.Workbook()
        # Remove default empty sheet once we create real ones
        default_ws = wb.active
        if not sheets:
            return ToolResult(ok=False, tool="build_xlsx", error="At least one sheet specification is required")

        header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        body_font = Font(name="Calibri", size=10)
        formula_font = Font(name="Calibri", size=10, bold=True, color="0B5394")
        title_font = Font(name="Calibri", size=14, bold=True, color="1F4E79")

        if title:
            wb.properties.title = title

        created_sheets: list[str] = []
        formula_count = 0
        total_rows = 0

        for idx, spec in enumerate(sheets):
            name = str(spec.get("name") or f"Sheet{idx + 1}")[:31]
            ws = default_ws if idx == 0 else wb.create_sheet(title=name)
            ws.title = name
            created_sheets.append(name)

            row_cursor = 1
            if spec.get("title"):
                ws.cell(row=row_cursor, column=1, value=str(spec["title"])).font = title_font
                row_cursor += 2

            headers = spec.get("headers") or []
            if headers:
                for col_i, h in enumerate(headers, 1):
                    cell = ws.cell(row=row_cursor, column=col_i, value=h)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                ws.freeze_panes = ws.cell(row=row_cursor + 1, column=1)
                row_cursor += 1

            for r in spec.get("rows") or []:
                for col_i, val in enumerate(r, 1):
                    cell = ws.cell(row=row_cursor, column=col_i, value=val)
                    if isinstance(val, str) and val.startswith("="):
                        cell.font = formula_font
                        formula_count += 1
                    else:
                        cell.font = body_font
                row_cursor += 1
                total_rows += 1

            for note in spec.get("notes") or []:
                ws.cell(row=row_cursor + 1, column=1, value=str(note)).font = Font(
                    name="Calibri", size=9, italic=True, color="595959"
                )
                row_cursor += 1

            # Auto-fit column widths heuristically
            widths = spec.get("column_widths") or {}
            max_col = max([len(headers)] + [len(r) for r in (spec.get("rows") or [])] + [1])
            for col_i in range(1, max_col + 1):
                col_letter = get_column_letter(col_i)
                if col_letter in widths:
                    ws.column_dimensions[col_letter].width = float(widths[col_letter])
                    continue
                best = 10
                for row_cells in ws.iter_rows(min_col=col_i, max_col=col_i, values_only=True):
                    val = row_cells[0]
                    if val is None:
                        continue
                    s = str(val)
                    if s.startswith("="):
                        best = max(best, 14)
                    else:
                        best = max(best, min(len(s) + 3, 45))
                ws.column_dimensions[col_letter].width = best

        out.parent.mkdir(parents=True, exist_ok=True)
        wb.save(str(out))
        wb.close()

        # Re-open validation check
        check_wb = openpyxl.load_workbook(str(out), read_only=True)
        verified_sheets = list(check_wb.sheetnames)
        check_wb.close()

        return ToolResult(
            ok=True,
            tool="build_xlsx",
            data={
                "path": str(out),
                "sheets": verified_sheets,
                "total_data_rows": total_rows,
                "formula_count": formula_count,
                "size_bytes": out.stat().st_size,
            },
            files=[str(out)],
        )
    except ImportError:
        return ToolResult(ok=False, tool="build_xlsx", error="openpyxl is not installed")
    except Exception as exc:
        return ToolResult(ok=False, tool="build_xlsx", error=f"{type(exc).__name__}: {exc}")
