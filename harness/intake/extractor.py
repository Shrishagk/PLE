"""Deterministic extraction of engineering parameters from text and documents.

Extracts structured records for:
- dimensions & geometry (m, mm, cm, ft, in, sq ft, m², etc.)
- loads & forces (kN, N, lbf, kip, kN/m, kN/m², psf, plf, kN·m, kip-ft)
- material properties (MPa, GPa, psi, ksi, f'c, fy, E, gamma, density, friction angle)
- hydraulic / HVAC / mechanical values (GPM, L/s, CFM, m³/h, BTU/h, ton, kW, Pa, psi, °C, °F)
- electrical ratings (V, kV, A, kA, VA, kVA, MVA, W, kW, MW, Hz, PF, AWG, kcmil, ohm)
- codes and standards (ACI, AISC, ASCE, IBC, NEC, NFPA, ASHRAE, IEEE, ASTM, Eurocode, ISO)
- constraints (must, shall, maximum, minimum, no clash, limit, factor of safety, etc.)
"""

from __future__ import annotations

import re
from typing import Any

# Regex patterns (pattern, unit_group_index)
_NUM = r"[-+]?\d{1,3}(?:,\d{3})*(?:\.\d+)?|[-+]?\d+(?:\.\d+)?"

PARAM_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "dimensions": [
        re.compile(
            rf"(?P<label>[A-Za-z][A-Za-z0-9_\s/-]{{0,24}}?)?\s*[:=]?\s*"
            rf"(?P<value>{_NUM})\s*"
            rf"(?P<unit>mm|cm|km|m|ft|in\.?|inches|feet|m2|m²|ft2|ft²|sq\.?\s*ft|sq\.?\s*m|m3|m³)\b",
            re.I,
        ),
        re.compile(
            rf"(?P<value>{_NUM})\s*(?P<x>[x×])\s*(?P<value2>{_NUM})\s*"
            rf"(?P<unit>mm|cm|m|ft|in\.?)\b",
            re.I,
        ),
    ],
    "loads": [
        re.compile(
            rf"(?P<label>[A-Za-z][A-Za-z0-9_\s/'-]{{0,24}}?)?\s*[:=]?\s*"
            rf"(?P<value>{_NUM})\s*"
            rf"(?P<unit>kN/m2|kN/m²|kN/m|kN·m|kN-m|kNm|kN|MN|lbf|lbs?|kips?|psf|pcf|plf|kip-ft|k-ft|N/mm2|N/mm²)\b",
            re.I,
        ),
    ],
    "materials": [
        re.compile(
            rf"(?P<label>f'?c|f_?y|f_?u|E_?[cs]?|gamma|γ|phi|φ|c'|cohesion|unit weight|"
            rf"compressive strength|yield strength|modulus|density|bearing capacity|q_?all|q_?u|SPT\s*N)?"
            rf"\s*[:=]?\s*(?P<value>{_NUM})\s*"
            rf"(?P<unit>GPa|MPa|kPa|Pa|ksi|psi|kN/m3|kN/m³|kg/m3|kg/m³|pcf|deg|degrees|°)\b",
            re.I,
        ),
        re.compile(
            r"\b(?P<value>A(?:992|36|572|615|706|500|325|490)|W\d{1,2}[x×]\d{1,3}|"
            r"HSS\d+(?:\.\d+)?[x×]\d+(?:\.\d+)?[x×]\d+(?:/\d+)?|"
            r"C\d{2}/\d{2}|Grade\s*\d+|#(?:[3-9]|1[0148])\s*@\s*\d+)\b"
        ),
    ],
    "mechanical": [
        re.compile(
            rf"(?P<label>[A-Za-z][A-Za-z0-9_\s/-]{{0,24}}?)?\s*[:=]?\s*"
            rf"(?P<value>{_NUM})\s*"
            rf"(?P<unit>GPM|gpm|CFM|cfm|L/s|l/s|m3/h|m³/h|BTU/h|Btu/hr|MBH|tons?|TR|"
            rf"kW_?th|in\.?\s*w\.?g\.?|inH2O|bar|°C|°F|degC|degF|rpm|RPM)\b",
        ),
    ],
    "electrical": [
        re.compile(
            rf"(?P<label>[A-Za-z][A-Za-z0-9_\s/-]{{0,24}}?)?\s*[:=]?\s*"
            rf"(?P<value>{_NUM})\s*"
            rf"(?P<unit>MVA|kVA|VA|MW|kW|kVAR|kA|mA|kV|V|Hz|AWG|kcmil|MCM|ohms?|Ω|pf|PF)\b",
        ),
        re.compile(
            r"\b(?P<value>\d{3}\s*/\s*\d{3}\s*V|\d+[- ]phase|3[Φφ]|1[Φφ]|"
            r"\d+\s*A\s+(?:panel|breaker|feeder|main|bus))\b",
            re.I,
        ),
    ],
}

CODE_PATTERN = re.compile(
    r"\b("
    r"ACI\s*318(?:-\d{2,4})?|"
    r"AISC\s*(?:360|341|358)(?:-\d{2,4})?|"
    r"ASCE\s*7(?:-\d{2,4})?|"
    r"IBC\s*\d{4}|"
    r"NEC(?:\s*\d{4})?|"
    r"NFPA\s*\d+(?:-\d{2,4})?|"
    r"ASHRAE\s*(?:90\.1|62\.1|55|15)(?:-\d{2,4})?|"
    r"IEEE\s*\d+(?:\.\d+)?|"
    r"ASTM\s*[A-Z]\d+(?:-\d{2,4})?|"
    r"ISO\s*\d+(?:-\d{2,4})?|"
    r"EN\s*\d{4}(?:-\d+)*|"
    r"IFC\s*4(?:x\d)?|"
    r"AASHTO(?:\s*LRFD)?|"
    r"IPC\s*\d{4}|IMC\s*\d{4}|IECC\s*\d{4}|"
    r"UL\s*\d+|NEMA\s*[A-Z0-9]+|"
    r"SMACNA|AMCA|ARI|AHRI"
    r")\b",
    re.I,
)

CONSTRAINT_RE = re.compile(
    r"[^.\n;]*(?:\b(?:must|shall|required|maximum|minimum|max\.?|min\.?|"
    r"no\s+clash(?:es)?|clash[- ]free|not\s+exceed|at\s+least|at\s+most|"
    r"factor\s+of\s+safety|FOS|FS\s*[≥>=]|clear(?:ance)?|setback|comply\s+with|"
    r"within\s+±?\d+|allowable|limit(?:ed)?\s+to|round(?:ed)?\s+to)\b)[^.\n;]*",
    re.I,
)

DELIVERABLE_FILE_RE = re.compile(
    r"([A-Za-z0-9_./\\-]+\.(?:pdf|xlsx|xls|csv|docx|doc|ifc|dxf|dwg|md|txt|json|png|svg|html|step|stp))",
    re.I,
)

UNIT_SYSTEM_PATTERNS = {
    "SI": re.compile(r"\b(?:SI\s+units?|metric|kN/m|MPa|kPa|mm|kg/m|L/s|°C)\b", re.I),
    "US": re.compile(r"\b(?:US\s+customary|imperial|kip|ksi|psi|psf|plf|CFM|GPM|BTU|°F|ft|in\.)\b", re.I),
}


def _clean_number(raw: str) -> float | str:
    try:
        return float(raw.replace(",", ""))
    except (ValueError, AttributeError):
        return raw


def extract_parameters(
    text: str,
    *,
    source: str = "",
    max_per_category: int = 40,
) -> dict[str, list[dict[str, Any]]]:
    """Extract structured engineering parameters grouped by category."""
    if not text:
        return {k: [] for k in ("dimensions", "loads", "materials", "mechanical", "electrical", "codes", "constraints")}

    results: dict[str, list[dict[str, Any]]] = {}
    for category, patterns in PARAM_PATTERNS.items():
        seen: set[tuple[str, str]] = set()
        items: list[dict[str, Any]] = []
        for pat in patterns:
            for match in pat.finditer(text):
                gd = match.groupdict()
                val_raw = (gd.get("value") or "").strip()
                unit = (gd.get("unit") or "").strip()
                label = (gd.get("label") or "").strip(" :=\t\n")
                if "value2" in gd and gd.get("value2"):
                    raw_str = f"{val_raw} x {gd['value2'].strip()}"
                    value: Any = raw_str
                elif any(ch.isalpha() for ch in val_raw):
                    value = val_raw
                else:
                    value = _clean_number(val_raw)
                key = (str(value), unit.lower())
                if key in seen or not val_raw:
                    continue
                seen.add(key)
                rec: dict[str, Any] = {"value": value, "unit": unit, "raw": match.group(0).strip()}
                if label and len(label) <= 32:
                    rec["label"] = label
                if source:
                    rec["source"] = source
                items.append(rec)
                if len(items) >= max_per_category:
                    break
            if len(items) >= max_per_category:
                break
        results[category] = items

    codes: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for match in CODE_PATTERN.finditer(text):
        code = re.sub(r"\s+", " ", match.group(1)).strip().upper()
        if code not in seen_codes:
            seen_codes.add(code)
            rec = {"value": code, "unit": "", "raw": match.group(0).strip()}
            if source:
                rec["source"] = source
            codes.append(rec)
    results["codes"] = codes[:max_per_category]

    constraints: list[dict[str, Any]] = []
    seen_cons: set[str] = set()
    for match in CONSTRAINT_RE.finditer(text):
        sent = re.sub(r"\s+", " ", match.group(0)).strip()
        if 8 <= len(sent) <= 240 and sent.lower() not in seen_cons:
            seen_cons.add(sent.lower())
            rec = {"value": sent, "unit": "", "raw": sent}
            if source:
                rec["source"] = source
            constraints.append(rec)
            if len(constraints) >= max_per_category:
                break
    results["constraints"] = constraints

    return results


def merge_parameters(
    target: dict[str, list[dict[str, Any]]],
    addition: dict[str, list[dict[str, Any]]],
    *,
    max_per_category: int = 80,
) -> dict[str, list[dict[str, Any]]]:
    """Merge extracted parameter dictionaries without duplicates."""
    for cat, items in addition.items():
        bucket = target.setdefault(cat, [])
        existing = {(str(x.get("value")), str(x.get("unit", "")).lower()) for x in bucket}
        for item in items:
            key = (str(item.get("value")), str(item.get("unit", "")).lower())
            if key in existing:
                continue
            existing.add(key)
            bucket.append(item)
            if len(bucket) >= max_per_category:
                break
    return target


def detect_unit_system(text: str) -> str:
    """Infer dominant unit system ('SI', 'US', 'mixed', or '')."""
    si_hits = len(UNIT_SYSTEM_PATTERNS["SI"].findall(text or ""))
    us_hits = len(UNIT_SYSTEM_PATTERNS["US"].findall(text or ""))
    if si_hits and us_hits:
        if si_hits >= 3 * us_hits:
            return "SI"
        if us_hits >= 3 * si_hits:
            return "US"
        return "mixed"
    if si_hits:
        return "SI"
    if us_hits:
        return "US"
    return ""


def extract_mentioned_deliverables(text: str) -> list[str]:
    """Extract candidate output file paths mentioned in a prompt."""
    found: list[str] = []
    seen: set[str] = set()
    for match in DELIVERABLE_FILE_RE.finditer(text or ""):
        path = match.group(1).strip().strip(".,;:\"'()")
        if path.lower() in seen:
            continue
        seen.add(path.lower())
        found.append(path)
    return found
