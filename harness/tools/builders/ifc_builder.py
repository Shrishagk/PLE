"""IFC4 BIM model builder (IfcOpenShell when installed, valid STEP IFC4 fallback).

Each element dict describes an axis-aligned engineering component:
  {
    "type": "IfcBeam" | "IfcColumn" | "IfcWall" | "IfcSlab" | "IfcDuctSegment" | "IfcPipeSegment" | "IfcFooting",
    "name": "B-101",
    "origin": [x, y, z],       # meters (min corner)
    "size": [dx, dy, dz],      # meters (positive extents)
    "properties": {"Material": "A992", ...}  # optional
  }
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from harness.types import ToolResult

_ALLOWED_TYPES = {
    "IFCBEAM": "IFCBEAM",
    "IFCCOLUMN": "IFCCOLUMN",
    "IFCWALL": "IFCWALL",
    "IFCSLAB": "IFCSLAB",
    "IFCFOOTING": "IFCFOOTING",
    "IFCDUCTSEGMENT": "IFCDUCTSEGMENT",
    "IFCPIPESEGMENT": "IFCPIPESEGMENT",
    "IFCELECTRICDISTRIBUTIONBOARD": "IFCELECTRICDISTRIBUTIONBOARD",
    "IFCBUILDINGELEMENTPROXY": "IFCBUILDINGELEMENTPROXY",
}


def _ifc_guid() -> str:
    """Generate a deterministic-length 22-char IFC GlobalId."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
    num = uuid.uuid4().int
    out = []
    for _ in range(22):
        out.append(chars[num & 63])
        num >>= 6
    return "".join(reversed(out))


def _esc(val: str) -> str:
    return str(val).replace("'", "''")


def build_ifc4(
    output_path: str | Path,
    elements: list[dict[str, Any]],
    *,
    project_name: str = "PLE Project",
    building_name: str = "Main Building",
    storey_name: str = "Level 1",
    storey_elevation: float = 0.0,
) -> ToolResult:
    """Build a schema-valid IFC4 STEP file containing the specified 3D elements."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    # Validate element specs up front
    normalized: list[dict[str, Any]] = []
    for idx, el in enumerate(elements):
        raw_type = str(el.get("type") or "IfcBuildingElementProxy")
        step_type = _ALLOWED_TYPES.get(raw_type.upper(), "IFCBUILDINGELEMENTPROXY")
        origin = el.get("origin") or [0.0, 0.0, 0.0]
        size = el.get("size") or [1.0, 1.0, 1.0]
        if len(origin) != 3 or len(size) != 3:
            return ToolResult(ok=False, tool="build_ifc4", error=f"Element {idx} origin/size must be 3-tuples")
        if any(float(s) <= 0 for s in size):
            return ToolResult(ok=False, tool="build_ifc4", error=f"Element {idx} size extents must be > 0")
        normalized.append({
            "step_type": step_type,
            "name": str(el.get("name") or f"{raw_type}_{idx + 1}"),
            "origin": [float(c) for c in origin],
            "size": [float(s) for s in size],
            "properties": dict(el.get("properties") or {}),
        })

    # Try ifcopenshell first when available
    try:
        import ifcopenshell
        import ifcopenshell.api

        model = ifcopenshell.api.run("project.create_file", version="IFC4")
        project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name=project_name)
        length_unit = ifcopenshell.api.run("unit.add_si_unit", model, unit_type="LENGTHUNIT")
        area_unit = ifcopenshell.api.run("unit.add_si_unit", model, unit_type="AREAUNIT")
        volume_unit = ifcopenshell.api.run("unit.add_si_unit", model, unit_type="VOLUMEUNIT")
        ifcopenshell.api.run("unit.assign_unit", model, units=[length_unit, area_unit, volume_unit])
        ctx = ifcopenshell.api.run("context.add_context", model, context_type="Model")
        body = ifcopenshell.api.run(
            "context.add_context",
            model,
            context_type="Model",
            context_identifier="Body",
            target_view="MODEL_VIEW",
            parent=ctx,
        )
        site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="Site")
        bldg = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name=building_name)
        storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name=storey_name)
        storey.Elevation = float(storey_elevation)
        ifcopenshell.api.run("aggregate.assign_object", model, relating_object=project, products=[site])
        ifcopenshell.api.run("aggregate.assign_object", model, relating_object=site, products=[bldg])
        ifcopenshell.api.run("aggregate.assign_object", model, relating_object=bldg, products=[storey])

        for el in normalized:
            ifc_cls = el["step_type"]
            # Map back to CamelCase class name if present
            cls_map = {
                "IFCBEAM": "IfcBeam",
                "IFCCOLUMN": "IfcColumn",
                "IFCWALL": "IfcWall",
                "IFCSLAB": "IfcSlab",
                "IFCFOOTING": "IfcFooting",
                "IFCDUCTSEGMENT": "IfcDuctSegment",
                "IFCPIPESEGMENT": "IfcPipeSegment",
                "IFCELECTRICDISTRIBUTIONBOARD": "IfcElectricDistributionBoard",
                "IFCBUILDINGELEMENTPROXY": "IfcBuildingElementProxy",
            }
            prod = ifcopenshell.api.run(
                "root.create_entity", model, ifc_class=cls_map.get(ifc_cls, "IfcBuildingElementProxy"), name=el["name"]
            )
            ifcopenshell.api.run("spatial.assign_container", model, relating_structure=storey, products=[prod])
            if el["properties"]:
                pset = ifcopenshell.api.run("pset.add_pset", model, product=prod, name="PLE_Properties")
                ifcopenshell.api.run("pset.edit_pset", model, pset=pset, properties=el["properties"])
            ox, oy, oz = el["origin"]
            sx, sy, sz = el["size"]
            rep = ifcopenshell.api.run(
                "geometry.add_profile_representation",
                model,
                context=body,
                profile=model.create_entity("IfcRectangleProfileDef", ProfileType="AREA", XDim=sx, YDim=sy),
                depth=sz,
            )
            ifcopenshell.api.run("geometry.assign_representation", model, product=prod, representation=rep)
            matrix = [
                [1.0, 0.0, 0.0, ox + sx / 2.0],
                [0.0, 1.0, 0.0, oy + sy / 2.0],
                [0.0, 0.0, 1.0, oz],
                [0.0, 0.0, 0.0, 1.0],
            ]
            ifcopenshell.api.run("geometry.edit_object_placement", model, product=prod, matrix=matrix)

        model.write(str(out))
        return ToolResult(
            ok=True,
            tool="build_ifc4",
            data={"path": str(out), "schema": "IFC4", "element_count": len(normalized), "backend": "ifcopenshell"},
            files=[str(out)],
        )
    except ImportError:
        pass
    except Exception as exc:
        return ToolResult(ok=False, tool="build_ifc4", error=f"ifcopenshell error: {type(exc).__name__}: {exc}")

    # Pure-Python ISO 10303-21 IFC4 STEP emitter
    lines: list[str] = []
    next_id = 1

    def emit(entity: str) -> int:
        nonlocal next_id
        eid = next_id
        next_id += 1
        lines.append(f"#{eid}={entity};")
        return eid

    origin_id = emit("IFCCARTESIANPOINT((0.,0.,0.))")
    dir_z = emit("IFCDIRECTION((0.,0.,1.))")
    dir_x = emit("IFCDIRECTION((1.,0.,0.))")
    axis_world = emit(f"IFCAXIS2PLACEMENT3D(#{origin_id},#{dir_z},#{dir_x})")
    ctx_id = emit(f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#{axis_world},$)")
    u_len = emit("IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)")
    u_area = emit("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)")
    u_vol = emit("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)")
    units_id = emit(f"IFCUNITASSIGNMENT((#{u_len},#{u_area},#{u_vol}))")
    proj_id = emit(f"IFCPROJECT('{_ifc_guid()}',$,'{_esc(project_name)}',$,$,$,$,(#{ctx_id}),#{units_id})")
    site_place = emit(f"IFCLOCALPLACEMENT($,#{axis_world})")
    site_id = emit(f"IFCSITE('{_ifc_guid()}',$,'Site',$,$,#{site_place},$,$,.ELEMENT.,$,$,$,$,$)")
    bldg_place = emit(f"IFCLOCALPLACEMENT(#{site_place},#{axis_world})")
    bldg_id = emit(f"IFCBUILDING('{_ifc_guid()}',$,'{_esc(building_name)}',$,$,#{bldg_place},$,$,.ELEMENT.,$,$,$)")
    st_pt = emit(f"IFCCARTESIANPOINT((0.,0.,{storey_elevation:.4f}))")
    st_ax = emit(f"IFCAXIS2PLACEMENT3D(#{st_pt},#{dir_z},#{dir_x})")
    st_place = emit(f"IFCLOCALPLACEMENT(#{bldg_place},#{st_ax})")
    st_id = emit(f"IFCBUILDINGSTOREY('{_ifc_guid()}',$,'{_esc(storey_name)}',$,$,#{st_place},$,$,.ELEMENT.,{storey_elevation:.4f})")

    emit(f"IFCRELAGGREGATES('{_ifc_guid()}',$,$,$,#{proj_id},(#{site_id}))")
    emit(f"IFCRELAGGREGATES('{_ifc_guid()}',$,$,$,#{site_id},(#{bldg_id}))")
    emit(f"IFCRELAGGREGATES('{_ifc_guid()}',$,$,$,#{bldg_id},(#{st_id}))")

    prod_ids: list[str] = []
    for el in normalized:
        ox, oy, oz = el["origin"]
        sx, sy, sz = el["size"]
        # Store exact min-corner placement and positive box dimensions (ExtrudedAreaSolid)
        p_orig = emit(f"IFCCARTESIANPOINT(({ox:.4f},{oy:.4f},{oz:.4f}))")
        p_ax = emit(f"IFCAXIS2PLACEMENT3D(#{p_orig},#{dir_z},#{dir_x})")
        p_place = emit(f"IFCLOCALPLACEMENT(#{st_place},#{p_ax})")

        prof_pt = emit(f"IFCCARTESIANPOINT(({sx / 2.0:.4f},{sy / 2.0:.4f}))")
        prof_ax = emit(f"IFCAXIS2PLACEMENT2D(#{prof_pt},$)")
        prof_id = emit(f"IFCRECTANGLEPROFILEDEF(.AREA.,$,#{prof_ax},{sx:.4f},{sy:.4f})")
        solid_id = emit(f"IFCEXTRUDEDAREASOLID(#{prof_id},#{axis_world},#{dir_z},{sz:.4f})")
        shape_rep = emit(f"IFCSHAPEREPRESENTATION(#{ctx_id},'Body','SweptSolid',(#{solid_id}))")
        prod_shape = emit(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{shape_rep}))")

        st_type = el["step_type"]
        gid = _ifc_guid()
        nm = _esc(el["name"])
        if st_type in ("IFCDUCTSEGMENT", "IFCPIPESEGMENT", "IFCELECTRICDISTRIBUTIONBOARD"):
            eid = emit(f"{st_type}('{gid}',$,'{nm}',$,$,#{p_place},#{prod_shape},$,$)")
        elif st_type == "IFCBUILDINGELEMENTPROXY":
            eid = emit(f"{st_type}('{gid}',$,'{nm}',$,$,#{p_place},#{prod_shape},$,$)")
        else:
            eid = emit(f"{st_type}('{gid}',$,'{nm}',$,$,#{p_place},#{prod_shape},$,$)")
        prod_ids.append(f"#{eid}")

        if el["properties"]:
            prop_refs = []
            for pk, pv in el["properties"].items():
                if isinstance(pv, bool):
                    val_expr = f"IFCBOOLEAN(.{'T' if pv else 'F'}.)"
                elif isinstance(pv, (int, float)):
                    val_expr = f"IFCREAL({float(pv):.6g})"
                else:
                    val_expr = f"IFCLABEL('{_esc(str(pv))}')"
                pr = emit(f"IFCPROPERTYSINGLEVALUE('{_esc(str(pk))}',$,{val_expr},$)")
                prop_refs.append(f"#{pr}")
            pset = emit(f"IFCPROPERTYSET('{_ifc_guid()}',$,'PLE_Properties',$,({','.join(prop_refs)}))")
            emit(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',$,$,$,(#{eid}),#{pset})")

    if prod_ids:
        emit(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('{_ifc_guid()}',$,$,$,({','.join(prod_ids)}),#{st_id})")

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    header = (
        "ISO-10303-21;\n"
        "HEADER;\n"
        "FILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');\n"
        f"FILE_NAME('{_esc(out.name)}','{ts}',('ple-harness'),('PLE'),'ple-harness','ple-harness','');\n"
        "FILE_SCHEMA(('IFC4'));\n"
        "ENDSEC;\n"
        "DATA;\n"
    )
    footer = "ENDSEC;\nEND-ISO-10303-21;\n"
    out.write_text(header + "\n".join(lines) + "\n" + footer, encoding="utf-8")

    return ToolResult(
        ok=True,
        tool="build_ifc4",
        data={
            "path": str(out),
            "schema": "IFC4",
            "element_count": len(normalized),
            "size_bytes": out.stat().st_size,
            "backend": "step-emitter",
        },
        files=[str(out)],
        warnings=["ifcopenshell unavailable; used pure-Python STEP IFC4 fallback emitter"],
    )
