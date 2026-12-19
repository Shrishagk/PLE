"""PDF drawing & specification reader (text, bboxes, callouts, page raster crops)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from harness.types import ToolResult

CALLOUT_RE = re.compile(
    r"\b(?:\d+[\"']?\s*[x×]\s*\d+[\"']?|"
    r"W\d{1,2}[x×]\d{1,3}|"
    r"HSS\d+(?:\.\d+)?[x×]\d+(?:\.\d+)?[x×]\d+(?:/\d+)?|"
    r"#(?:[3-9]|1[0148])\s*@\s*\d+|"
    r"\d+(?:\.\d+)?\s*(?:mm|in|ft|m|kN|MPa|kPa|CFM|GPM|V|A|kVA|kW)|"
    r"(?:TYP|EQ|SIM|UNO|CL|EL|INV|FFE|TOC|TOS|BOD|BOP)\b\.?)",
    re.I,
)


def read_pdf_text(
    path: str | Path,
    *,
    start_page: int = 1,
    end_page: int | None = None,
    include_bboxes: bool = False,
) -> ToolResult:
    """Extract text (and optional word/block bounding boxes) from a PDF page range."""
    p = Path(path)
    if not p.is_file():
        return ToolResult(ok=False, tool="read_pdf_text", error=f"File not found: {p}")
    try:
        import fitz

        pages: list[dict[str, Any]] = []
        with fitz.open(str(p)) as doc:
            total = len(doc)
            s = max(1, start_page) - 1
            e = min(total, end_page if end_page is not None else min(total, s + 10))
            for idx in range(s, e):
                page = doc[idx]
                entry: dict[str, Any] = {
                    "page": idx + 1,
                    "width": page.rect.width,
                    "height": page.rect.height,
                    "text": page.get_text("text") or "",
                }
                if include_bboxes:
                    blocks = []
                    for b in page.get_text("blocks")[:200]:
                        if len(b) >= 5 and str(b[4]).strip():
                            blocks.append({"bbox": [round(float(x), 1) for x in b[:4]], "text": str(b[4]).strip()})
                    entry["blocks"] = blocks
                pages.append(entry)
                del page
        return ToolResult(
            ok=True,
            tool="read_pdf_text",
            data={"path": str(p), "total_pages": total, "pages": pages, "backend": "pymupdf"},
        )
    except ImportError:
        pass
    except Exception as exc:
        return ToolResult(ok=False, tool="read_pdf_text", error=f"{type(exc).__name__}: {exc}")

    # Fallback: pdfplumber
    try:
        import pdfplumber

        pages = []
        with pdfplumber.open(str(p)) as pdf:
            total = len(pdf.pages)
            s = max(1, start_page) - 1
            e = min(total, end_page if end_page is not None else min(total, s + 10))
            for idx in range(s, e):
                page = pdf.pages[idx]
                pages.append({
                    "page": idx + 1,
                    "width": float(page.width),
                    "height": float(page.height),
                    "text": page.extract_text() or "",
                })
        return ToolResult(
            ok=True,
            tool="read_pdf_text",
            data={"path": str(p), "total_pages": total, "pages": pages, "backend": "pdfplumber"},
            warnings=["PyMuPDF (fitz) unavailable; fell back to pdfplumber"],
        )
    except ImportError:
        return ToolResult(ok=False, tool="read_pdf_text", error="Neither PyMuPDF (fitz) nor pdfplumber is installed")
    except Exception as exc:
        return ToolResult(ok=False, tool="read_pdf_text", error=f"{type(exc).__name__}: {exc}")


def extract_pdf_callouts(path: str | Path, *, page_num: int = 1) -> ToolResult:
    """Extract engineering callouts with bounding boxes from a drawing PDF page."""
    p = Path(path)
    if not p.is_file():
        return ToolResult(ok=False, tool="extract_pdf_callouts", error=f"File not found: {p}")
    try:
        import fitz

        callouts: list[dict[str, Any]] = []
        with fitz.open(str(p)) as doc:
            if not (1 <= page_num <= len(doc)):
                return ToolResult(ok=False, tool="extract_pdf_callouts", error=f"page_num {page_num} out of range (1..{len(doc)})")
            page = doc[page_num - 1]
            for b in page.get_text("blocks"):
                if len(b) < 5:
                    continue
                txt = str(b[4]).strip()
                matches = CALLOUT_RE.findall(txt)
                if matches:
                    callouts.append({
                        "bbox": [round(float(x), 1) for x in b[:4]],
                        "text": txt[:200],
                        "matches": list(dict.fromkeys(m.strip() for m in matches))[:10],
                    })
        return ToolResult(
            ok=True,
            tool="extract_pdf_callouts",
            data={"path": str(p), "page": page_num, "count": len(callouts), "callouts": callouts},
        )
    except ImportError:
        return ToolResult(ok=False, tool="extract_pdf_callouts", error="PyMuPDF (fitz) is not installed")
    except Exception as exc:
        return ToolResult(ok=False, tool="extract_pdf_callouts", error=f"{type(exc).__name__}: {exc}")


def render_pdf_crop(
    path: str | Path,
    page_num: int,
    output_path: str | Path,
    *,
    bbox: list[float] | None = None,
    dpi: int = 200,
) -> ToolResult:
    """Render a PDF page or callout region to a PNG image for visual cross-checking."""
    p = Path(path)
    out = Path(output_path)
    if not p.is_file():
        return ToolResult(ok=False, tool="render_pdf_crop", error=f"File not found: {p}")
    try:
        import fitz

        with fitz.open(str(p)) as doc:
            if not (1 <= page_num <= len(doc)):
                return ToolResult(ok=False, tool="render_pdf_crop", error=f"page_num {page_num} out of range")
            page = doc[page_num - 1]
            clip = fitz.Rect(*bbox) if bbox and len(bbox) == 4 else None
            pix = page.get_pixmap(dpi=dpi, clip=clip)
            out.parent.mkdir(parents=True, exist_ok=True)
            pix.save(str(out))
            w, h = pix.width, pix.height
        return ToolResult(
            ok=True,
            tool="render_pdf_crop",
            data={"page": page_num, "dpi": dpi, "width": w, "height": h, "bbox": bbox},
            files=[str(out)],
        )
    except ImportError:
        return ToolResult(ok=False, tool="render_pdf_crop", error="PyMuPDF (fitz) is not installed")
    except Exception as exc:
        return ToolResult(ok=False, tool="render_pdf_crop", error=f"{type(exc).__name__}: {exc}")
