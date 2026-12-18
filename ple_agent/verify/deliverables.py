"""Check that every file the task requires was actually produced."""
from pathlib import Path

CHECKERS = {}


def _open_xlsx(p):
    import openpyxl
    openpyxl.load_workbook(p)


def _open_docx(p):
    import docx
    docx.Document(str(p))


CHECKERS[".xlsx"] = _open_xlsx
CHECKERS[".docx"] = _open_docx


def check_deliverables(required, base_dir):
    """required: list of file paths (relative to base_dir). Returns {"ok": bool, "defects": [str]}."""
    base = Path(base_dir)
    defects = []
    for rel in required:
        p = base / rel
        if not p.exists():
            defects.append(f"missing deliverable: {rel}")
        elif p.stat().st_size == 0:
            defects.append(f"empty deliverable: {rel}")
        else:
            opener = CHECKERS.get(p.suffix.lower())
            if opener:
                try:
                    opener(p)
                except Exception as e:
                    defects.append(f"cannot open {rel}: {type(e).__name__}")
    return {"ok": not defects, "defects": defects}