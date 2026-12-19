"""Engineering report and calculation memo builder (Markdown, DOCX, PDF)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.types import ToolResult


def build_markdown_report(
    output_path: str | Path,
    title: str,
    sections: list[dict[str, Any]],
    *,
    metadata: dict[str, str] | None = None,
) -> ToolResult:
    """Write a structured Markdown engineering memo."""
    out = Path(output_path)
    lines = [f"# {title}", ""]
    if metadata:
        for k, v in metadata.items():
            lines.append(f"**{k}:** {v}  ")
        lines.append("")
    for sec in sections:
        heading = str(sec.get("heading") or "").strip()
        if heading:
            lines.append(f"## {heading}")
            lines.append("")
        body = str(sec.get("body") or "").strip()
        if body:
            lines.append(body)
            lines.append("")
        table = sec.get("table")
        if isinstance(table, dict) and table.get("headers"):
            headers = [str(h) for h in table["headers"]]
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
            for row in table.get("rows") or []:
                lines.append("| " + " | ".join(str(c) for c in row) + " |")
            lines.append("")
    content = "\n".join(lines).rstrip() + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    return ToolResult(
        ok=True,
        tool="build_markdown_report",
        data={"path": str(out), "size_bytes": out.stat().st_size, "sections": len(sections)},
        files=[str(out)],
    )


def build_docx_report(
    output_path: str | Path,
    title: str,
    sections: list[dict[str, Any]],
    *,
    metadata: dict[str, str] | None = None,
) -> ToolResult:
    """Write a formatted Word (.docx) engineering calculation memo."""
    out = Path(output_path)
    try:
        import docx

        doc = docx.Document()
        doc.add_heading(title, level=0)
        if metadata:
            p = doc.add_paragraph()
            for k, v in metadata.items():
                r_k = p.add_run(f"{k}: ")
                r_k.bold = True
                p.add_run(f"{v}\n")

        for sec in sections:
            heading = str(sec.get("heading") or "").strip()
            if heading:
                doc.add_heading(heading, level=1)
            body = str(sec.get("body") or "").strip()
            if body:
                for para in body.split("\n\n"):
                    doc.add_paragraph(para.strip())
            table = sec.get("table")
            if isinstance(table, dict) and table.get("headers"):
                headers = [str(h) for h in table["headers"]]
                rows = table.get("rows") or []
                tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
                tbl.style = "Table Grid"
                for ci, h in enumerate(headers):
                    cell = tbl.rows[0].cells[ci]
                    cell.text = h
                    if cell.paragraphs and cell.paragraphs[0].runs:
                        cell.paragraphs[0].runs[0].bold = True
                for ri, row in enumerate(rows, 1):
                    for ci, val in enumerate(row[: len(headers)]):
                        tbl.rows[ri].cells[ci].text = str(val)

        out.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(out))

        # Validate by reopening
        check = docx.Document(str(out))
        para_count = len(check.paragraphs)
        return ToolResult(
            ok=True,
            tool="build_docx_report",
            data={
                "path": str(out),
                "size_bytes": out.stat().st_size,
                "paragraphs": para_count,
                "sections": len(sections),
            },
            files=[str(out)],
        )
    except ImportError:
        return ToolResult(ok=False, tool="build_docx_report", error="python-docx is not installed")
    except Exception as exc:
        return ToolResult(ok=False, tool="build_docx_report", error=f"{type(exc).__name__}: {exc}")


def build_pdf_report(
    output_path: str | Path,
    title: str,
    sections: list[dict[str, Any]],
    *,
    metadata: dict[str, str] | None = None,
) -> ToolResult:
    """Write a PDF engineering report using ReportLab if installed, else PyMuPDF (fitz)."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    # Render plain structured lines for PyMuPDF fallback or Story for ReportLab
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        doc = SimpleDocTemplate(str(out), pagesize=letter, title=title)
        styles = getSampleStyleSheet()
        story: list[Any] = [Paragraph(title, styles["Title"]), Spacer(1, 10)]
        if metadata:
            for k, v in metadata.items():
                story.append(Paragraph(f"<b>{k}:</b> {v}", styles["Normal"]))
            story.append(Spacer(1, 12))
        for sec in sections:
            if sec.get("heading"):
                story.append(Paragraph(str(sec["heading"]), styles["Heading2"]))
            if sec.get("body"):
                for para in str(sec["body"]).split("\n\n"):
                    story.append(Paragraph(para.replace("\n", "<br/>"), styles["Normal"]))
                story.append(Spacer(1, 6))
            table = sec.get("table")
            if isinstance(table, dict) and table.get("headers"):
                data = [[str(h) for h in table["headers"]]] + [
                    [str(c) for c in r] for r in (table.get("rows") or [])
                ]
                tbl = Table(data, repeatRows=1)
                tbl.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E79")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                ]))
                story.append(tbl)
                story.append(Spacer(1, 10))
        doc.build(story)
        return ToolResult(
            ok=True,
            tool="build_pdf_report",
            data={"path": str(out), "size_bytes": out.stat().st_size, "backend": "reportlab"},
            files=[str(out)],
        )
    except ImportError:
        pass
    except Exception as exc:
        return ToolResult(ok=False, tool="build_pdf_report", error=f"reportlab error: {type(exc).__name__}: {exc}")

    # Fallback: PyMuPDF (fitz)
    try:
        import fitz

        doc = fitz.open()
        page_w, page_h = 612, 792  # Letter
        margin = 50
        y = margin
        page = doc.new_page(width=page_w, height=page_h)

        def _write_line(text: str, *, fontsize: float = 10, bold: bool = False, spacing: float = 14) -> None:
            nonlocal page, y
            if y > page_h - margin:
                page = doc.new_page(width=page_w, height=page_h)
                y = margin
            fontname = "hebo" if bold else "helv"
            page.insert_text((margin, y), text[:110], fontsize=fontsize, fontname=fontname)
            y += spacing

        _write_line(title, fontsize=16, bold=True, spacing=22)
        if metadata:
            for k, v in metadata.items():
                _write_line(f"{k}: {v}", fontsize=9, spacing=13)
            y += 8

        for sec in sections:
            if sec.get("heading"):
                y += 6
                _write_line(str(sec["heading"]), fontsize=12, bold=True, spacing=18)
            if sec.get("body"):
                for raw_line in str(sec["body"]).splitlines():
                    text = raw_line.strip()
                    if not text:
                        y += 6
                        continue
                    # Simple word wrap at ~90 chars
                    while len(text) > 90:
                        split = text.rfind(" ", 0, 90)
                        if split <= 0:
                            split = 90
                        _write_line(text[:split], fontsize=10, spacing=13)
                        text = text[split:].lstrip()
                    _write_line(text, fontsize=10, spacing=13)
            table = sec.get("table")
            if isinstance(table, dict) and table.get("headers"):
                y += 4
                _write_line(" | ".join(str(h) for h in table["headers"]), fontsize=9, bold=True, spacing=13)
                for row in table.get("rows") or []:
                    _write_line(" | ".join(str(c) for c in row), fontsize=9, spacing=12)
                y += 6

        doc.save(str(out))
        pages = len(doc)
        doc.close()
        return ToolResult(
            ok=True,
            tool="build_pdf_report",
            data={"path": str(out), "size_bytes": out.stat().st_size, "pages": pages, "backend": "pymupdf"},
            files=[str(out)],
            warnings=["reportlab unavailable; fell back to PyMuPDF plain-text PDF renderer"],
        )
    except ImportError:
        return ToolResult(ok=False, tool="build_pdf_report", error="Neither reportlab nor PyMuPDF (fitz) is installed")
    except Exception as exc:
        return ToolResult(ok=False, tool="build_pdf_report", error=f"pymupdf error: {type(exc).__name__}: {exc}")
