"""Numeric checks (Member 4): bad Excel cells and mixed unit systems in the deliverables, plus reusable limit and
recomputation helpers. Interface: async run(session, state, llm=None, notes=None) -> VerifyReport."""

from __future__ import annotations

import io
import math
import posixpath
import re
from typing import Any

from harness.types import Check, VerifyReport
from harness.verify.deliverables import MAX_OPEN_BYTES, file_size, resolve

METRIC = r"(?:kPa|MPa|GPa|kN|mm|cm|m2|m3|kW|kV|L/s)"
US = r"(?:psf|psi|ksf|ksi|kips?|ft2|ft|in|gpm|cfm|hp)"
NUM = r"\d[\d,]*(?:\.\d+)?"
TEXT_EXT = {".md", ".txt", ".csv"}


def xlsx_defects(data: bytes, name: str) -> list[str]:
    """Flag NaN/inf and Excel error cells (#DIV/0!, #REF!, ...)."""
    import openpyxl
    out: list[str] = []
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    out.append(f"{name}!{ws.title}!{c.coordinate} is NaN/inf")
                elif isinstance(v, str) and v.startswith("#") and v.endswith(("!", "?", "A")):
                    out.append(f"{name}!{ws.title}!{c.coordinate} is an error value {v}")
    return out


def mixed_units_defects(text: str, name: str) -> list[str]:
    """Heuristic: a number+metric unit AND a number+US unit in the same document."""
    m, u = re.search(rf"{NUM}\s*{METRIC}\b", text), re.search(rf"{NUM}\s*{US}\b", text)
    if m and u:
        return [f"{name} mixes metric ('{m.group(0).strip()}') and US units ('{u.group(0).strip()}'): "
                "state the conversion or use one system"]
    return []


def check_limit(name: str, value, limit: float, kind: str = "max") -> list[str]:
    """kind='max': value must be <= limit; kind='min': value must be >= limit."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return [f"{name}: no value reported"]
    if kind == "max" and value > limit:
        return [f"{name} = {value} exceeds the limit {limit}"]
    if kind == "min" and value < limit:
        return [f"{name} = {value} is below the required {limit}"]
    return []


def check_recomputed(name: str, reported: float, recomputed: float, rel_tol: float = 0.02) -> list[str]:
    if not math.isclose(reported, recomputed, rel_tol=rel_tol, abs_tol=1e-9):
        return [f"{name}: reported {reported} but independent recomputation gives {recomputed} (tol {rel_tol:.0%})"]
    return []


async def run(session: Any, state: Any, llm=None, notes=None) -> VerifyReport:
    defects: list[str] = []
    checked = 0
    for d in state.contract.deliverables:
        full = resolve(d.path, session.workdir)
        ext = posixpath.splitext(full)[1].lower()
        if ext not in TEXT_EXT and ext not in (".xlsx", ".xlsm"):
            continue
        size = await file_size(session, full)
        if not size or size > MAX_OPEN_BYTES:
            continue  # missing/empty files are reported by the deliverables check
        try:
            data = await session.read_file(full)
            if ext in TEXT_EXT:
                defects += mixed_units_defects(data.decode("utf-8", "replace"), d.path)
            else:
                defects += xlsx_defects(data, d.path)
            checked += 1
        except Exception as exc:
            defects.append(f"could not check {d.path}: {type(exc).__name__}")
    ok = not defects
    return VerifyReport(
        ok=ok,
        score=1.0 if ok else 0.0,
        defects=defects,
        checks=[Check("numeric", ok, "; ".join(defects) or f"{checked} file(s) checked, no numeric problems")],
    )
