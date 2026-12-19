"""Geometry, IFC4 schema, and 3D AABB clash detection checks."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from harness.intake.parsers import parse_dxf, parse_ifc
from harness.tools.remote import is_local_session, open_for_read
from harness.types import Check, VerifyReport

_STEP_RE = re.compile(r"^\s*#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;\s*$")
_REF_RE = re.compile(r"#(\d+)")
_STEP_NUM = r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?"
_COORD_RE = re.compile(rf"\(\s*({_STEP_NUM})\s*,\s*({_STEP_NUM})(?:\s*,\s*({_STEP_NUM}))?\s*\)")
_QUOTED_RE = re.compile(r"'([^']*)'")

_CLASH_PRODUCT_TYPES = {
    "IFCBEAM", "IFCCOLUMN", "IFCWALL", "IFCWALLSTANDARDCASE", "IFCSLAB",
    "IFCFOOTING", "IFCDUCTSEGMENT", "IFCPIPESEGMENT", "IFCELECTRICDISTRIBUTIONBOARD",
    "IFCBUILDINGELEMENTPROXY", "IFCFLOWSEGMENT",
}


def extract_ifc_boxes(path: str | Path) -> list[dict[str, Any]]:
    """Extract axis-aligned bounding boxes (AABBs) from IFC4 extruded rectangle solids.

    Works with pure-Python STEP parsing (compatible with `build_ifc4`) and
    also uses `ifcopenshell` when installed if needed.
    """
    p = Path(path)
    entities: dict[int, tuple[str, str]] = {}
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _STEP_RE.match(line)
        if m:
            entities[int(m.group(1))] = (m.group(2), m.group(3))

    def _point(eid: int) -> tuple[float, float, float] | None:
        rec = entities.get(eid)
        if not rec or rec[0] != "IFCCARTESIANPOINT":
            return None
        cm = _COORD_RE.search(rec[1])
        if not cm:
            return None
        return (float(cm.group(1)), float(cm.group(2)), float(cm.group(3) or 0.0))

    def _placement_origin(pid: int, depth: int = 0) -> tuple[float, float, float]:
        if depth > 10 or pid not in entities:
            return (0.0, 0.0, 0.0)
        etype, args = entities[pid]
        if etype != "IFCLOCALPLACEMENT":
            return (0.0, 0.0, 0.0)
        refs = [int(r) for r in _REF_RE.findall(args)]
        # IFCLOCALPLACEMENT(PlacementRelTo, RelativePlacement)
        base = (0.0, 0.0, 0.0)
        local = (0.0, 0.0, 0.0)
        if args.lstrip().startswith("$"):
            if refs:
                ax = entities.get(refs[0])
                if ax and ax[0] == "IFCAXIS2PLACEMENT3D":
                    ax_refs = [int(r) for r in _REF_RE.findall(ax[1])]
                    if ax_refs:
                        local = _point(ax_refs[0]) or (0.0, 0.0, 0.0)
        elif len(refs) >= 2:
            base = _placement_origin(refs[0], depth + 1)
            ax = entities.get(refs[1])
            if ax and ax[0] == "IFCAXIS2PLACEMENT3D":
                ax_refs = [int(r) for r in _REF_RE.findall(ax[1])]
                if ax_refs:
                    local = _point(ax_refs[0]) or (0.0, 0.0, 0.0)
        elif len(refs) == 1:
            ax = entities.get(refs[0])
            if ax and ax[0] == "IFCAXIS2PLACEMENT3D":
                ax_refs = [int(r) for r in _REF_RE.findall(ax[1])]
                if ax_refs:
                    local = _point(ax_refs[0]) or (0.0, 0.0, 0.0)
        return (base[0] + local[0], base[1] + local[1], base[2] + local[2])

    boxes: list[dict[str, Any]] = []
    for eid, (etype, args) in entities.items():
        if etype not in _CLASH_PRODUCT_TYPES:
            continue
        refs = [int(r) for r in _REF_RE.findall(args)]
        quoted = _QUOTED_RE.findall(args)
        name = quoted[1] if len(quoted) >= 2 else f"{etype}_{eid}"
        place_id = next((r for r in refs if entities.get(r, ("", ""))[0] == "IFCLOCALPLACEMENT"), None)
        shape_id = next((r for r in refs if entities.get(r, ("", ""))[0] == "IFCPRODUCTDEFINITIONSHAPE"), None)
        if place_id is None or shape_id is None:
            continue
        ox, oy, oz = _placement_origin(place_id)
        # Walk shape -> rep -> solid -> profile
        s_refs = [int(r) for r in _REF_RE.findall(entities[shape_id][1])]
        for sr in s_refs:
            rep = entities.get(sr)
            if not rep or rep[0] != "IFCSHAPEREPRESENTATION":
                continue
            for sol_r in [int(r) for r in _REF_RE.findall(rep[1])]:
                sol = entities.get(sol_r)
                if not sol or sol[0] != "IFCEXTRUDEDAREASOLID":
                    continue
                parts = sol[1].split(",")
                try:
                    depth_z = float(parts[-1].strip())
                except ValueError:
                    continue
                prof_refs = [int(r) for r in _REF_RE.findall(sol[1])]
                if not prof_refs:
                    continue
                prof = entities.get(prof_refs[0])
                if prof and prof[0] == "IFCRECTANGLEPROFILEDEF":
                    pp = [p.strip() for p in prof[1].split(",")]
                    try:
                        sx = float(pp[-2])
                        sy = float(pp[-1])
                    except (ValueError, IndexError):
                        continue
                    px, py = 0.0, 0.0
                    pos_refs = [int(r) for r in _REF_RE.findall(prof[1])]
                    if pos_refs:
                        pos_ent = entities.get(pos_refs[0])
                        if pos_ent and pos_ent[0] == "IFCAXIS2PLACEMENT2D":
                            p2_refs = [int(r) for r in _REF_RE.findall(pos_ent[1])]
                            if p2_refs:
                                pt2 = _point(p2_refs[0])
                                if pt2 is not None:
                                    px, py = pt2[0], pt2[1]
                    min_x = ox + px - sx / 2.0
                    min_y = oy + py - sy / 2.0
                    boxes.append({
                        "id": eid,
                        "type": etype,
                        "name": name,
                        "min": [min_x, min_y, oz],
                        "max": [min_x + sx, min_y + sy, oz + depth_z],
                    })
    return boxes


def detect_aabb_clashes(
    boxes: list[dict[str, Any]],
    *,
    tolerance: float = 1e-4,
    ignore_same_type: bool = False,
) -> list[dict[str, Any]]:
    """Detect pairwise 3D AABB overlaps exceeding `tolerance` meters."""
    clashes: list[dict[str, Any]] = []
    n = len(boxes)
    for i in range(n):
        a = boxes[i]
        amin, amax = a["min"], a["max"]
        for j in range(i + 1, n):
            b = boxes[j]
            if ignore_same_type and a.get("type") == b.get("type"):
                continue
            bmin, bmax = b["min"], b["max"]
            ox = min(amax[0], bmax[0]) - max(amin[0], bmin[0])
            oy = min(amax[1], bmax[1]) - max(amin[1], bmin[1])
            oz = min(amax[2], bmax[2]) - max(amin[2], bmin[2])
            if ox > tolerance and oy > tolerance and oz > tolerance:
                loc = [
                    round(0.5 * (max(amin[0], bmin[0]) + min(amax[0], bmax[0])), 3),
                    round(0.5 * (max(amin[1], bmin[1]) + min(amax[1], bmax[1])), 3),
                    round(0.5 * (max(amin[2], bmin[2]) + min(amax[2], bmax[2])), 3),
                ]
                clashes.append({
                    "a_id": a.get("id"),
                    "a_name": a.get("name"),
                    "a_type": a.get("type"),
                    "b_id": b.get("id"),
                    "b_name": b.get("name"),
                    "b_type": b.get("type"),
                    "overlap": [round(ox, 4), round(oy, 4), round(oz, 4)],
                    "overlap_volume_m3": round(ox * oy * oz, 6),
                    "location": loc,
                })
    return clashes


def validate_ifc_file(
    path: str | Path,
    *,
    required_types: list[str] | None = None,
    check_clashes: bool = True,
    clash_tolerance: float = 1e-4,
) -> VerifyReport:
    """Validate an IFC4 file: header/schema, spatial hierarchy, required types, and clashes."""
    p = Path(path)
    if not p.is_file():
        return VerifyReport(
            ok=False,
            score=0.0,
            defects=[f"IFC file not found: {p}"],
            checks=[Check(f"ifc_exists:{p.name}", False, "file missing", "critical")],
        )

    parsed = parse_ifc(p)
    if not parsed.get("ok"):
        return VerifyReport(
            ok=False,
            score=0.0,
            defects=[f"IFC parse failed for {p.name}: {parsed.get('error')}"],
            checks=[Check(f"ifc_parse:{p.name}", False, parsed.get("error", ""), "critical")],
        )

    meta = parsed["metadata"]
    schema = str(meta.get("schema") or "UNKNOWN").upper()
    counts = {k.upper(): int(v) for k, v in (meta.get("entity_counts") or {}).items()}
    checks: list[Check] = []
    defects: list[str] = []
    recs: list[str] = []

    # 1. Schema check
    schema_ok = schema.startswith("IFC4") or schema.startswith("IFC2X3")
    checks.append(Check("ifc_schema", schema_ok, f"schema={schema}", "error" if not schema_ok else "info"))
    if not schema_ok:
        defects.append(f"Unexpected IFC schema '{schema}' in {p.name} (expected IFC4)")
        recs.append("Export the BIM model with FILE_SCHEMA(('IFC4')).")

    # 2. Spatial hierarchy check
    for req in ("IFCPROJECT", "IFCSITE", "IFCBUILDING", "IFCBUILDINGSTOREY"):
        present = counts.get(req, 0) > 0
        checks.append(Check(f"ifc_hierarchy:{req}", present, f"count={counts.get(req, 0)}", "error" if not present else "info"))
        if not present:
            defects.append(f"IFC missing spatial hierarchy entity {req}")
            recs.append(f"Ensure spatial container {req} is defined and linked via IfcRelAggregates.")

    # 3. Required domain entity types
    for rtype in (required_types or []):
        rt_u = rtype.upper()
        present = counts.get(rt_u, 0) > 0
        checks.append(Check(f"ifc_entity:{rt_u}", present, f"count={counts.get(rt_u, 0)}", "error" if not present else "info"))
        if not present:
            defects.append(f"IFC missing required entity type {rtype}")

    # 4. Clash detection
    if check_clashes:
        boxes = extract_ifc_boxes(p)
        clashes = detect_aabb_clashes(boxes, tolerance=clash_tolerance)
        if clashes:
            checks.append(
                Check(
                    "ifc_clashes",
                    False,
                    f"{len(clashes)} hard clash(es) detected across {len(boxes)} elements",
                    "error",
                    "Reroute clashing MEP/structural elements and re-run geometry validation.",
                )
            )
            for c in clashes[:10]:
                defects.append(
                    f"Clash: {c['a_type']} '{c['a_name']}' (#{c['a_id']}) vs "
                    f"{c['b_type']} '{c['b_name']}' (#{c['b_id']}) at {c['location']} "
                    f"(vol={c['overlap_volume_m3']} m3)"
                )
            recs.append("Adjust vertical elevation or horizontal offset of clashing elements to clear overlaps.")
        else:
            checks.append(Check("ifc_clashes", True, f"0 clashes across {len(boxes)} bounding boxes", "info"))

    ok = len(defects) == 0
    score = round(sum(1 for c in checks if c.passed) / max(len(checks), 1), 3)
    return VerifyReport(ok=ok, score=score, defects=defects, checks=checks, recommendations=recs)


def validate_dxf_file(path: str | Path) -> VerifyReport:
    """Validate basic integrity and entity presence of a DXF drawing deliverable."""
    p = Path(path)
    parsed = parse_dxf(p)
    if not parsed.get("ok"):
        return VerifyReport(
            ok=False,
            score=0.0,
            defects=[f"DXF validation failed for {p.name}: {parsed.get('error')}"],
            checks=[Check(f"dxf:{p.name}", False, parsed.get("error", ""), "error")],
        )
    total = sum((parsed["metadata"].get("entity_counts") or {}).values())
    if total == 0:
        return VerifyReport(
            ok=False,
            score=0.5,
            defects=[f"DXF {p.name} contains 0 entities"],
            checks=[Check(f"dxf_entities:{p.name}", False, "0 entities", "error")],
            recommendations=["Populate modelspace geometry before saving DXF."],
        )
    return VerifyReport(
        ok=True,
        score=1.0,
        checks=[Check(f"dxf:{p.name}", True, f"{total} entities parsed", "info")],
    )


async def run(session: Any, state: Any, llm=None, notes=None) -> VerifyReport:
    """Loop hook: validate any IFC or DXF deliverables listed in the output contract.

    Works in both local test directories and remote taskbridge sessions by
    fetching deliverable bytes from the task container before validation.
    """
    contract = getattr(state, "contract", None)
    if not contract or not getattr(contract, "deliverables", None):
        return VerifyReport(
            ok=True,
            score=1.0,
            checks=[Check("geometry", True, "no IFC/DXF deliverables in contract", "info")],
        )

    geom_deliverables = [
        d for d in contract.deliverables
        if Path(d.path).suffix.lower() in (".ifc", ".dxf")
    ]
    if not geom_deliverables:
        return VerifyReport(
            ok=True,
            score=1.0,
            checks=[Check("geometry", True, "no IFC/DXF deliverables in contract", "info")],
        )

    local_mode = is_local_session(session)
    workdir = getattr(session, "workdir", "") or ""
    checks: list[Check] = []
    defects: list[str] = []
    recs: list[str] = []

    def _rewrite_report(rep: VerifyReport, tmp_name: str, display_path: str) -> None:
        for chk in rep.checks:
            if tmp_name in chk.name:
                chk.name = chk.name.replace(tmp_name, Path(display_path).name)
            if tmp_name in chk.message:
                chk.message = chk.message.replace(tmp_name, display_path)
            checks.append(chk)
        for defect in rep.defects:
            defects.append(defect.replace(tmp_name, display_path))
        recs.extend(rep.recommendations)

    for d in geom_deliverables:
        ext = Path(d.path).suffix.lower()
        if local_mode:
            p = Path(d.path) if Path(d.path).is_absolute() or not workdir else Path(workdir) / d.path
            if not p.is_file():
                if d.required:
                    msg = f"Geometry deliverable missing: {d.path}"
                    checks.append(Check(f"geometry:{d.path}", False, msg, "critical"))
                    defects.append(msg)
                    recs.append(f"Create and write valid {ext} deliverable at {d.path}.")
                continue
            rep = validate_ifc_file(p) if ext == ".ifc" else validate_dxf_file(p)
            checks.extend(rep.checks)
            defects.extend(rep.defects)
            recs.extend(rep.recommendations)
            continue

        try:
            async with open_for_read(session, d.path) as (tmp_path, display_path):
                rep = validate_ifc_file(tmp_path) if ext == ".ifc" else validate_dxf_file(tmp_path)
                _rewrite_report(rep, tmp_path.name, display_path)
        except Exception as exc:
            if type(exc).__name__ == "Cancelled":
                raise
            if d.required:
                msg = f"Geometry check failed to read {d.path}: {exc}"
                checks.append(Check(f"geometry:{d.path}", False, msg, "critical"))
                defects.append(msg)
                recs.append(f"Create and write valid {ext} deliverable at {d.path}.")
            else:
                checks.append(Check(f"geometry:{d.path}", True, f"optional file unavailable: {exc}", "info"))

    if not checks:
        return VerifyReport(
            ok=True,
            score=1.0,
            checks=[Check("geometry", True, "no geometry deliverables required", "info")],
        )
    ok = len(defects) == 0
    score = round(sum(1 for c in checks if c.passed) / max(len(checks), 1), 3)
    return VerifyReport(ok=ok, score=score, defects=defects, checks=checks, recommendations=recs)
