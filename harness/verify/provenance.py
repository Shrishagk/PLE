"""Provenance and unit-consistency audit for engineering quantities and reports."""

from __future__ import annotations

import re
from typing import Any

from harness.tools.calc.units import are_compatible, unit_dimension
from harness.types import Check, ProvenanceRecord, VerifyReport

_CITATION_RE = re.compile(
    r"(?:source|ref|boring|sheet|page|p\.|fig\.|table|aci|aisc|asce|nec|nfpa|ashrae|ieee|astm|assumption|assumed)",
    re.I,
)
_QTY_WITH_UNIT_RE = re.compile(
    r"\b(\d+(?:,\d{3})*(?:\.\d+)?)\s*(mm|cm|m|ft|in\.?|kN/m2|kN/m²|kN/m|kN·m|kN|MPa|GPa|kPa|Pa|psi|ksi|psf|pcf|CFM|GPM|L/s|kW|MW|kVA|VA|V|A|kA|BTU/h|tons?|°C|°F)\b"
)


def audit_provenance_records(records: list[ProvenanceRecord]) -> VerifyReport:
    """Verify every ProvenanceRecord has a finite value, unit, and source/assumption."""
    checks: list[Check] = []
    defects: list[str] = []
    recs: list[str] = []

    for rec in records:
        if not rec.source and not rec.is_assumption:
            msg = f"Quantity '{rec.name}' ({rec.value} {rec.unit}) lacks source citation or assumption flag"
            checks.append(Check(f"provenance:{rec.name}", False, msg, "error", "Cite file/page/cell or mark is_assumption=True"))
            defects.append(msg)
            recs.append(f"Add source reference for '{rec.name}'.")
        elif rec.is_assumption and not rec.note:
            msg = f"Assumption '{rec.name}' ({rec.value} {rec.unit}) has no rationale"
            checks.append(Check(f"provenance:{rec.name}", False, msg, "warning", "Document engineering rationale"))
            defects.append(msg)
        else:
            checks.append(Check(f"provenance:{rec.name}", True, f"traced to {rec.source or 'labeled assumption'}", "info"))

    ok = len(defects) == 0
    score = 1.0 if not records else max(0.0, 1.0 - len(defects) / len(records))
    return VerifyReport(ok=ok, score=round(score, 3), defects=defects, checks=checks, recommendations=recs)


def check_unit_consistency(pairs: list[tuple[str, str, str]]) -> VerifyReport:
    """Validate dimensional compatibility for (label, unit_actual, unit_expected) tuples."""
    checks: list[Check] = []
    defects: list[str] = []
    recs: list[str] = []
    for label, u_act, u_exp in pairs:
        if are_compatible(u_act, u_exp):
            checks.append(Check(f"unit:{label}", True, f"{u_act} compatible with {u_exp}", "info"))
        else:
            d_act = unit_dimension(u_act)
            d_exp = unit_dimension(u_exp)
            msg = f"Unit mismatch for '{label}': got '{u_act}' ({d_act}), expected compatible with '{u_exp}' ({d_exp})"
            checks.append(Check(f"unit:{label}", False, msg, "error", f"Convert '{label}' to {u_exp}"))
            defects.append(msg)
            recs.append(f"Convert '{label}' from {u_act} to {u_exp}.")
    ok = len(defects) == 0
    score = 1.0 if not pairs else round((len(pairs) - len(defects)) / len(pairs), 3)
    return VerifyReport(ok=ok, score=score, defects=defects, checks=checks, recommendations=recs)


def audit_report_text(text: str, *, expected_unit_system: str = "") -> VerifyReport:
    """Heuristic audit of a memo/report for unit consistency and source citations."""
    checks: list[Check] = []
    defects: list[str] = []
    recs: list[str] = []

    qty_matches = _QTY_WITH_UNIT_RE.findall(text or "")
    has_citations = bool(_CITATION_RE.search(text or ""))
    if qty_matches and not has_citations:
        msg = "Report contains engineering quantities without any source, code, or assumption citations"
        checks.append(Check("report_citations", False, msg, "warning", "Add drawing sheet, boring ID, or code citations"))
        defects.append(msg)
        recs.append("Cite input files/sheets/code clauses for every key parameter.")
    else:
        checks.append(Check("report_citations", True, f"{len(qty_matches)} quantities with citations present", "info"))

    if expected_unit_system in ("SI", "US") and qty_matches:
        si_units = {"m", "mm", "cm", "kn", "kn/m", "kn/m2", "kn/m²", "kn·m", "mpa", "gpa", "kpa", "pa", "l/s", "kw", "mw", "°c"}
        us_units = {"ft", "in", "in.", "psi", "ksi", "psf", "pcf", "cfm", "gpm", "btu/h", "ton", "tons", "°f"}
        found_si = sum(1 for _, u in qty_matches if u.lower() in si_units)
        found_us = sum(1 for _, u in qty_matches if u.lower() in us_units)
        if expected_unit_system == "SI" and found_us > max(2, found_si):
            msg = f"Expected SI units but report uses mostly US customary units ({found_us} US vs {found_si} SI)"
            checks.append(Check("unit_system", False, msg, "error", "Convert reported quantities to SI"))
            defects.append(msg)
            recs.append("Ensure deliverable quantities match the SI unit system in the output contract.")
        elif expected_unit_system == "US" and found_si > max(2, found_us):
            msg = f"Expected US customary units but report uses mostly SI units ({found_si} SI vs {found_us} US)"
            checks.append(Check("unit_system", False, msg, "error", "Convert reported quantities to US customary"))
            defects.append(msg)
            recs.append("Ensure deliverable quantities match the US customary unit system in the output contract.")
        else:
            checks.append(Check("unit_system", True, f"unit system aligns with {expected_unit_system}", "info"))

    ok = len(defects) == 0
    return VerifyReport(ok=ok, score=1.0 if ok else 0.7, defects=defects, checks=checks, recommendations=recs)
