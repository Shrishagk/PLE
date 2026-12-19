"""CAD (DXF) and BIM (IFC4) structured readers with pure-Python fallbacks."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

from harness.intake.parsers import parse_dxf, parse_ifc
from harness.types import ToolResult

_STEP_LINE_RE = re.compile(r"^\s*#(\d+)\s*=\s*(IFC[A-Z0-9_]+)\s*\((.*)\)\s*;\s*$")
_QUOTE_STR_RE = re.compile(r"'([^']*)'")


def read_dxf(path: str | Path) -> ToolResult:
    """Read DXF layers, entities, and annotations."""
    p = Path(path)
    if not p.is_file():
        return ToolResult(ok=False, tool="read_dxf", error=f"File not found: {p}")
    parsed = parse_dxf(p)
    if not parsed.get("ok"):
        return ToolResult(ok=False, tool="read_dxf", error=parsed.get("error", "DXF parse failed"))
    warnings: list[str] = []
    if parsed["metadata"].get("backend") != "ezdxf":
        warnings.append("ezdxf unavailable; used weaker pure-Python DXF ASCII fallback")
    return ToolResult(
        ok=True,
        tool="read_dxf",
        data={
            "summary": parsed["summary"],
            "metadata": parsed["metadata"],
            "annotations": parsed["text"].splitlines()[:200],
        },
        warnings=warnings,
    )


def read_ifc(path: str | Path) -> ToolResult:
    """Read IFC4 schema, entity counts, and spatial hierarchy (ifcopenshell or STEP fallback)."""
    p = Path(path)
    if not p.is_file():
        return ToolResult(ok=False, tool="read_ifc", error=f"File not found: {p}")
    parsed = parse_ifc(p)
    if not parsed.get("ok"):
        return ToolResult(ok=False, tool="read_ifc", error=parsed.get("error", "IFC parse failed"))

    # Also extract structured element records for STEP files so downstream checks can use them.
    elements: list[dict[str, Any]] = []
    if parsed["metadata"].get("backend") == "ifcopenshell":
        try:
            import ifcopenshell

            model = ifcopenshell.open(str(p))
            for ent in model.by_type("IfcProduct"):
                elements.append({
                    "id": ent.id(),
                    "type": ent.is_a(),
                    "global_id": getattr(ent, "GlobalId", "") or "",
                    "name": getattr(ent, "Name", "") or "",
                })
                if len(elements) >= 500:
                    break
        except Exception:
            pass
    else:
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            m = _STEP_LINE_RE.match(line)
            if not m:
                continue
            eid, etype, rest = int(m.group(1)), m.group(2), m.group(3)
            if etype in {
                "IFCPROJECT", "IFCSITE", "IFCBUILDING", "IFCBUILDINGSTOREY",
                "IFCWALL", "IFCWALLSTANDARDCASE", "IFCBEAM", "IFCCOLUMN",
                "IFCSLAB", "IFCFOOTING", "IFCDUCTSEGMENT", "IFCPIPESEGMENT",
                "IFCELECTRICDISTRIBUTIONBOARD", "IFCBUILDINGELEMENTPROXY",
                "IFCFLOWSEGMENT", "IFCFLOWTERMINAL", "IFCDOOR", "IFCWINDOW",
            }:
                quoted = _QUOTE_STR_RE.findall(rest)
                gid = quoted[0] if len(quoted) >= 1 else ""
                name = quoted[1] if len(quoted) >= 2 else ""
                elements.append({"id": eid, "type": etype, "global_id": gid, "name": name})
                if len(elements) >= 500:
                    break

    counts = parsed["metadata"].get("entity_counts") or dict(Counter(e["type"] for e in elements))
    warnings: list[str] = []
    if parsed["metadata"].get("backend") != "ifcopenshell":
        warnings.append("ifcopenshell unavailable; used weaker pure-Python STEP fallback")
    return ToolResult(
        ok=True,
        tool="read_ifc",
        data={
            "schema": parsed["metadata"].get("schema", "UNKNOWN"),
            "backend": parsed["metadata"].get("backend", ""),
            "summary": parsed["summary"],
            "entity_counts": counts,
            "elements": elements,
        },
        warnings=warnings,
    )
