"""Memory-safe document parsers for engineering project folders.

Supports:
- PDF (.pdf): PyMuPDF (fitz) primary, pdfplumber fallback
- Excel (.xlsx, .xlsm): openpyxl (read_only streaming mode)
- Legacy Excel (.xls): xlrd
- CSV (.csv, .tsv): csv module
- Word (.docx): python-docx (paragraphs + tables)
- Engineering drawings (.dxf): ezdxf primary, pure-Python ASCII DXF parser fallback
- BIM (.ifc): ifcopenshell primary, pure-Python IFC STEP parser fallback
- Images (.png, .jpg, .jpeg, .tif, .tiff, .bmp): Pillow metadata
- Text/structured (.txt, .md, .json, .xml, .yaml, .yml, .py): direct UTF-8 read

Every parser returns a dict with:
  ok, summary, text, page_count, sheet_count, metadata, error
"""

from __future__ import annotations

import csv
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

MAX_TEXT_CHARS = 25_000
MAX_PDF_PAGES_FULL = 40
MAX_XLSX_ROWS_PER_SHEET = 200
MAX_CSV_ROWS = 200


def _clip_text(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n[... {len(text) - limit} chars truncated]"


def parse_pdf(path: str | Path, *, max_pages: int = MAX_PDF_PAGES_FULL) -> dict[str, Any]:
    """Parse PDF text, page count, and drawing/spec classification."""
    path = Path(path)
    # Primary: PyMuPDF (fitz)
    try:
        import fitz

        chunks: list[str] = []
        drawing_signals = 0
        with fitz.open(str(path)) as doc:
            page_count = len(doc)
            meta = dict(doc.metadata or {})
            for idx in range(min(page_count, max_pages)):
                page = doc[idx]
                txt = page.get_text("text") or ""
                if len(txt.strip()) < 400 and len(page.get_drawings()) > 20:
                    drawing_signals += 1
                chunks.append(f"--- Page {idx + 1} ---\n{txt}")
                del page
            full_text = "\n".join(chunks)
        is_drawing = drawing_signals > 0 or bool(
            re.search(r"\b(?:sheet|scale|dwg|detail|elevation|section|plan|grid)\b", full_text[:3000], re.I)
        )
        cat = "drawing" if is_drawing else "specification"
        summary = f"PDF {cat}, {page_count} page(s), {len(full_text)} chars extracted"
        if meta.get("title"):
            summary += f", title='{meta['title'][:60]}'"
        return {
            "ok": True,
            "summary": summary,
            "text": _clip_text(full_text),
            "page_count": page_count,
            "sheet_count": 0,
            "category": cat,
            "metadata": {"backend": "pymupdf", "title": meta.get("title", ""), "author": meta.get("author", "")},
            "error": "",
        }
    except ImportError:
        pass
    except Exception as exc:
        return _err(f"pymupdf error: {type(exc).__name__}: {exc}")

    # Fallback: pdfplumber
    try:
        import pdfplumber

        chunks = []
        with pdfplumber.open(str(path)) as pdf:
            page_count = len(pdf.pages)
            for idx, page in enumerate(pdf.pages[:max_pages]):
                txt = page.extract_text() or ""
                chunks.append(f"--- Page {idx + 1} ---\n{txt}")
        full_text = "\n".join(chunks)
        return {
            "ok": True,
            "summary": f"PDF, {page_count} page(s), {len(full_text)} chars extracted",
            "text": _clip_text(full_text),
            "page_count": page_count,
            "sheet_count": 0,
            "category": "specification",
            "metadata": {"backend": "pdfplumber"},
            "error": "",
        }
    except ImportError:
        return _err("no PDF library installed (pymupdf/pdfplumber)")
    except Exception as exc:
        return _err(f"pdfplumber error: {type(exc).__name__}: {exc}")


def parse_xlsx(path: str | Path, *, max_rows: int = MAX_XLSX_ROWS_PER_SHEET) -> dict[str, Any]:
    """Stream-parse an Excel workbook (.xlsx/.xlsm) using openpyxl read_only mode."""
    path = Path(path)
    try:
        import openpyxl

        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        try:
            sheets = list(wb.sheetnames)
            sheet_info: dict[str, dict[str, Any]] = {}
            chunks: list[str] = []
            for name in sheets:
                ws = wb[name]
                rows_seen = 0
                sample_lines: list[str] = []
                headers: list[str] = []
                for row in ws.iter_rows(values_only=True):
                    vals = ["" if v is None else str(v).strip() for v in row]
                    if not any(vals):
                        continue
                    rows_seen += 1
                    if not headers:
                        headers = vals[:20]
                    if len(sample_lines) < 30:
                        sample_lines.append(" | ".join(vals[:20]))
                    if rows_seen >= max_rows:
                        break
                sheet_info[name] = {"rows_sampled": rows_seen, "headers": headers}
                chunks.append(f"=== Sheet: {name} ({rows_seen}+ rows) ===\n" + "\n".join(sample_lines))
        finally:
            wb.close()
        full_text = "\n\n".join(chunks)
        summary = f"XLSX, {len(sheets)} sheet(s): {', '.join(sheets[:6])}"
        return {
            "ok": True,
            "summary": summary,
            "text": _clip_text(full_text),
            "page_count": 0,
            "sheet_count": len(sheets),
            "category": "spreadsheet",
            "metadata": {"backend": "openpyxl", "sheets": sheets, "sheet_info": sheet_info},
            "error": "",
        }
    except ImportError:
        return _err("openpyxl not installed")
    except Exception as exc:
        return _err(f"openpyxl error: {type(exc).__name__}: {exc}")


def parse_xls(path: str | Path, *, max_rows: int = MAX_XLSX_ROWS_PER_SHEET) -> dict[str, Any]:
    """Parse legacy .xls spreadsheets using xlrd."""
    path = Path(path)
    try:
        import xlrd

        wb = xlrd.open_workbook(str(path))
        sheets = wb.sheet_names()
        chunks: list[str] = []
        for name in sheets:
            sh = wb.sheet_by_name(name)
            lines = []
            for r in range(min(sh.nrows, min(max_rows, 30))):
                vals = [str(sh.cell_value(r, c)).strip() for c in range(min(sh.ncols, 20))]
                if any(vals):
                    lines.append(" | ".join(vals))
            chunks.append(f"=== Sheet: {name} ({sh.nrows} rows x {sh.ncols} cols) ===\n" + "\n".join(lines))
        return {
            "ok": True,
            "summary": f"XLS, {len(sheets)} sheet(s): {', '.join(sheets[:6])}",
            "text": _clip_text("\n\n".join(chunks)),
            "page_count": 0,
            "sheet_count": len(sheets),
            "category": "spreadsheet",
            "metadata": {"backend": "xlrd", "sheets": sheets},
            "error": "",
        }
    except ImportError:
        return _err("xlrd not installed")
    except Exception as exc:
        return _err(f"xlrd error: {type(exc).__name__}: {exc}")


def parse_csv(path: str | Path, *, max_rows: int = MAX_CSV_ROWS) -> dict[str, Any]:
    """Parse CSV/TSV file with header and row count summary."""
    path = Path(path)
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    try:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            reader = csv.reader(fh, delimiter=delim)
            rows: list[list[str]] = []
            total = 0
            for row in reader:
                total += 1
                if len(rows) < min(max_rows, 50):
                    rows.append(row[:25])
                if total >= 5000:
                    break
        headers = rows[0] if rows else []
        text = "\n".join(" | ".join(r) for r in rows)
        return {
            "ok": True,
            "summary": f"CSV, {total}+ row(s), {len(headers)} col(s): {', '.join(headers[:6])}",
            "text": _clip_text(text),
            "page_count": 0,
            "sheet_count": 1,
            "category": "spreadsheet",
            "metadata": {"headers": headers, "rows_sampled": total},
            "error": "",
        }
    except Exception as exc:
        return _err(f"csv error: {type(exc).__name__}: {exc}")


def parse_docx(path: str | Path) -> dict[str, Any]:
    """Parse Word (.docx) document paragraphs and tables using python-docx."""
    path = Path(path)
    try:
        import docx

        doc = docx.Document(str(path))
        parts: list[str] = []
        para_count = 0
        for p in doc.paragraphs:
            t = p.text.strip()
            if t:
                parts.append(t)
                para_count += 1
        table_count = len(doc.tables)
        for ti, table in enumerate(doc.tables[:20], 1):
            parts.append(f"\n--- Table {ti} ---")
            for row in table.rows[:40]:
                parts.append(" | ".join(cell.text.strip().replace("\n", " ") for cell in row.cells[:15]))
        full_text = "\n".join(parts)
        return {
            "ok": True,
            "summary": f"DOCX, {para_count} paragraph(s), {table_count} table(s)",
            "text": _clip_text(full_text),
            "page_count": 0,
            "sheet_count": 0,
            "category": "specification",
            "metadata": {"backend": "python-docx", "paragraphs": para_count, "tables": table_count},
            "error": "",
        }
    except ImportError:
        return _err("python-docx not installed")
    except Exception as exc:
        return _err(f"python-docx error: {type(exc).__name__}: {exc}")


def _parse_dxf_ascii(path: Path) -> dict[str, Any]:
    """Pure-Python ASCII DXF parser fallback extracting layers, entities, and text."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    entity_counts: Counter[str] = Counter()
    layers: set[str] = set()
    texts: list[str] = []
    section = ""
    current_entity = ""
    i = 0
    n = len(lines)
    while i + 1 < n:
        code = lines[i].strip()
        val = lines[i + 1].strip()
        i += 2
        if code == "0" and val == "SECTION":
            if i + 1 < n and lines[i].strip() == "2":
                section = lines[i + 1].strip().upper()
                i += 2
            continue
        if code == "0" and val == "ENDSEC":
            section = ""
            current_entity = ""
            continue
        if section == "ENTITIES":
            if code == "0":
                current_entity = val.upper()
                entity_counts[current_entity] += 1
            elif code == "8" and val:
                layers.add(val)
            elif code in ("1", "3") and val and current_entity in ("TEXT", "MTEXT", "ATTRIB"):
                if len(texts) < 300:
                    texts.append(val)
        elif section == "TABLES" and code == "2" and val and not val.startswith("$"):
            if len(layers) < 200:
                layers.add(val)
    total_entities = sum(entity_counts.values())
    text_out = "\n".join(texts)
    top_entities = ", ".join(f"{k}:{v}" for k, v in entity_counts.most_common(6))
    summary = f"DXF (ascii), {total_entities} entities ({top_entities}), {len(layers)} layers"
    return {
        "ok": True,
        "summary": summary,
        "text": _clip_text(text_out),
        "page_count": 0,
        "sheet_count": 0,
        "category": "drawing",
        "metadata": {
            "backend": "ascii-dxf",
            "entity_counts": dict(entity_counts),
            "layers": sorted(layers)[:100],
            "text_count": len(texts),
        },
        "error": "",
    }


def parse_dxf(path: str | Path) -> dict[str, Any]:
    """Parse CAD DXF drawing via ezdxf if available, else pure-Python ASCII fallback."""
    path = Path(path)
    try:
        import ezdxf

        doc = ezdxf.readfile(str(path))
        msp = doc.modelspace()
        entity_counts: Counter[str] = Counter()
        layers = [layer.dxf.name for layer in doc.layers]
        texts: list[str] = []
        for e in msp:
            etype = e.dxftype()
            entity_counts[etype] += 1
            if etype in ("TEXT", "MTEXT") and len(texts) < 400:
                t = e.dxf.text if etype == "TEXT" else e.plain_text()
                if t and t.strip():
                    texts.append(t.strip())
        top_entities = ", ".join(f"{k}:{v}" for k, v in entity_counts.most_common(6))
        return {
            "ok": True,
            "summary": f"DXF {doc.dxfversion}, {sum(entity_counts.values())} entities ({top_entities}), {len(layers)} layers",
            "text": _clip_text("\n".join(texts)),
            "page_count": 0,
            "sheet_count": 0,
            "category": "drawing",
            "metadata": {
                "backend": "ezdxf",
                "dxf_version": doc.dxfversion,
                "entity_counts": dict(entity_counts),
                "layers": layers[:100],
                "text_count": len(texts),
            },
            "error": "",
        }
    except ImportError:
        try:
            return _parse_dxf_ascii(path)
        except Exception as exc:
            return _err(f"dxf ascii fallback error: {type(exc).__name__}: {exc}")
    except Exception as exc:
        return _err(f"ezdxf error: {type(exc).__name__}: {exc}")


_IFC_ENTITY_RE = re.compile(r"^\s*#(\d+)\s*=\s*(IFC[A-Z0-9_]+)\s*\(", re.M)
_IFC_SCHEMA_RE = re.compile(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", re.I)


def _parse_ifc_step(path: Path) -> dict[str, Any]:
    """Pure-Python STEP IFC parser fallback extracting schema and entity counts."""
    content = path.read_text(encoding="utf-8", errors="replace")
    schema_m = _IFC_SCHEMA_RE.search(content[:4000])
    schema = schema_m.group(1) if schema_m else "UNKNOWN"
    counts: Counter[str] = Counter()
    named_samples: list[str] = []
    for line in content.splitlines():
        m = _IFC_ENTITY_RE.match(line)
        if not m:
            continue
        etype = m.group(2)
        counts[etype] += 1
        if etype in (
            "IFCPROJECT", "IFCSITE", "IFCBUILDING", "IFCBUILDINGSTOREY",
            "IFCWALL", "IFCWALLSTANDARDCASE", "IFCBEAM", "IFCCOLUMN",
            "IFCSLAB", "IFCDUCTSEGMENT", "IFCPIPESEGMENT", "IFCELECTRICDISTRIBUTIONBOARD",
        ) and len(named_samples) < 120:
            named_samples.append(line.strip()[:160])
    top = ", ".join(f"{k}:{v}" for k, v in counts.most_common(8))
    return {
        "ok": True,
        "summary": f"IFC ({schema}), {sum(counts.values())} entities ({top})",
        "text": _clip_text("\n".join(named_samples)),
        "page_count": 0,
        "sheet_count": 0,
        "category": "bim",
        "metadata": {
            "backend": "step-fallback",
            "schema": schema,
            "entity_counts": dict(counts),
        },
        "error": "",
    }


def parse_ifc(path: str | Path) -> dict[str, Any]:
    """Parse IFC BIM file via ifcopenshell if installed, else STEP fallback."""
    path = Path(path)
    try:
        import ifcopenshell

        model = ifcopenshell.open(str(path))
        schema = model.schema
        counts: Counter[str] = Counter()
        samples: list[str] = []
        for ent in model:
            etype = ent.is_a()
            counts[etype] += 1
            if etype in (
                "IfcProject", "IfcSite", "IfcBuilding", "IfcBuildingStorey",
                "IfcWall", "IfcWallStandardCase", "IfcBeam", "IfcColumn",
                "IfcSlab", "IfcDuctSegment", "IfcPipeSegment",
            ) and len(samples) < 120:
                name = getattr(ent, "Name", "") or ""
                gid = getattr(ent, "GlobalId", "") or ""
                samples.append(f"{etype} [{gid}] {name}".strip())
        top = ", ".join(f"{k}:{v}" for k, v in counts.most_common(8))
        return {
            "ok": True,
            "summary": f"IFC ({schema}), {sum(counts.values())} entities ({top})",
            "text": _clip_text("\n".join(samples)),
            "page_count": 0,
            "sheet_count": 0,
            "category": "bim",
            "metadata": {"backend": "ifcopenshell", "schema": schema, "entity_counts": dict(counts)},
            "error": "",
        }
    except ImportError:
        try:
            return _parse_ifc_step(path)
        except Exception as exc:
            return _err(f"ifc fallback error: {type(exc).__name__}: {exc}")
    except Exception as exc:
        return _err(f"ifcopenshell error: {type(exc).__name__}: {exc}")


def parse_image(path: str | Path) -> dict[str, Any]:
    """Extract image metadata (dimensions, mode, format) using Pillow."""
    path = Path(path)
    try:
        from PIL import Image

        with Image.open(str(path)) as img:
            w, h = img.size
            mode = img.mode
            fmt = img.format or path.suffix.lstrip(".").upper()
        return {
            "ok": True,
            "summary": f"Image {fmt} {w}x{h} ({mode})",
            "text": "",
            "page_count": 1,
            "sheet_count": 0,
            "category": "drawing",
            "metadata": {"width": w, "height": h, "mode": mode, "format": fmt},
            "error": "",
        }
    except ImportError:
        return _err("Pillow not installed")
    except Exception as exc:
        return _err(f"image error: {type(exc).__name__}: {exc}")


def parse_text(path: str | Path, *, max_bytes: int = 200_000) -> dict[str, Any]:
    """Read plain text / JSON / Markdown / YAML / code files safely."""
    path = Path(path)
    try:
        with path.open("rb") as fh:
            raw = fh.read(max_bytes)
        text = raw.decode("utf-8", errors="replace")
        line_count = text.count("\n") + (1 if text else 0)
        ext = path.suffix.lower()
        cat = "data" if ext in (".json", ".xml", ".yaml", ".yml") else "document"
        extra = ""
        if ext == ".json":
            try:
                obj = json.loads(text)
                if isinstance(obj, dict):
                    extra = f", keys={list(obj.keys())[:8]}"
                elif isinstance(obj, list):
                    extra = f", list len={len(obj)}"
            except json.JSONDecodeError:
                extra = " (truncated/invalid JSON)"
        return {
            "ok": True,
            "summary": f"{ext.lstrip('.').upper() or 'TEXT'}, {line_count} line(s){extra}",
            "text": _clip_text(text),
            "page_count": 0,
            "sheet_count": 0,
            "category": cat,
            "metadata": {"lines": line_count},
            "error": "",
        }
    except Exception as exc:
        return _err(f"text read error: {type(exc).__name__}: {exc}")


def _err(message: str) -> dict[str, Any]:
    return {
        "ok": False,
        "summary": f"parse error: {message}",
        "text": "",
        "page_count": 0,
        "sheet_count": 0,
        "category": "other",
        "metadata": {},
        "error": message,
    }


def parse_file(path: str | Path) -> dict[str, Any]:
    """Dispatch parser by file extension."""
    p = Path(path)
    if not p.is_file():
        return _err(f"file not found: {p}")
    ext = p.suffix.lower()
    if ext == ".pdf":
        return parse_pdf(p)
    if ext in (".xlsx", ".xlsm"):
        return parse_xlsx(p)
    if ext == ".xls":
        return parse_xls(p)
    if ext in (".csv", ".tsv"):
        return parse_csv(p)
    if ext == ".docx":
        return parse_docx(p)
    if ext == ".dxf":
        return parse_dxf(p)
    if ext == ".ifc":
        return parse_ifc(p)
    if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"):
        return parse_image(p)
    if ext in (".txt", ".md", ".json", ".xml", ".yaml", ".yml", ".py", ".ini", ".cfg"):
        return parse_text(p)
    if ext == ".dwg":
        return {
            "ok": False,
            "summary": f"DWG binary drawing ({os.path.getsize(p)} bytes); convert to DXF/PDF to parse",
            "text": "",
            "page_count": 0,
            "sheet_count": 0,
            "category": "drawing",
            "metadata": {"needs_conversion": True},
            "error": "DWG is a proprietary binary format; convert to DXF or PDF",
        }
    return {
        "ok": False,
        "summary": f"unsupported file type: {ext or 'none'}",
        "text": "",
        "page_count": 0,
        "sheet_count": 0,
        "category": "other",
        "metadata": {},
        "error": f"unsupported extension {ext}",
    }
