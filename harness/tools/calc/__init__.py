"""Unit-safe calculation engine package. Exports TOOLS for the agent registry."""

from __future__ import annotations

import json
from typing import Any

from harness.tools.calc.engineering import (
    aci_rc_beam_flexure,
    consolidation_settlement,
    darcy_weisbach_loss,
    elastic_settlement,
    electrical_load_current,
    equivalent_duct_diameter,
    euler_buckling,
    hazen_williams_loss,
    hydronic_cooling_load,
    lifecycle_cost_npv,
    rational_runoff,
    simply_supported_beam_udl,
    terzaghi_bearing_capacity,
    transformer_fault_current,
    voltage_drop,
)
from harness.tools.calc.math_tools import (
    eval_expression,
    find_root,
    interpolate_1d,
    numeric_summary,
    solve_linear_system,
)
from harness.tools.calc.units import (
    are_compatible,
    convert_tool,
    convert_value,
    parse_quantity,
    unit_dimension,
)
from harness.tools.schema import ToolSpec


async def _tool_convert_units(session: Any, args: dict[str, Any]) -> str:
    res = convert_tool(float(args["value"]), str(args["from_unit"]), str(args["to_unit"]))
    return json.dumps(res.to_dict())


async def _tool_eval_math(session: Any, args: dict[str, Any]) -> str:
    vars_raw = args.get("variables_json") or "{}"
    variables = json.loads(vars_raw) if isinstance(vars_raw, str) else dict(vars_raw)
    res = eval_expression(str(args["expression"]), variables)
    return json.dumps(res.to_dict())


async def _tool_eng_calc(session: Any, args: dict[str, Any]) -> str:
    name = str(args["calculation"]).strip().lower()
    params = json.loads(args["params_json"]) if isinstance(args["params_json"], str) else dict(args["params_json"])
    dispatch = {
        "terzaghi_bearing_capacity": terzaghi_bearing_capacity,
        "consolidation_settlement": consolidation_settlement,
        "elastic_settlement": elastic_settlement,
        "rational_runoff": rational_runoff,
        "simply_supported_beam_udl": simply_supported_beam_udl,
        "euler_buckling": euler_buckling,
        "aci_rc_beam_flexure": aci_rc_beam_flexure,
        "darcy_weisbach_loss": darcy_weisbach_loss,
        "hazen_williams_loss": hazen_williams_loss,
        "equivalent_duct_diameter": equivalent_duct_diameter,
        "hydronic_cooling_load": hydronic_cooling_load,
        "lifecycle_cost_npv": lifecycle_cost_npv,
        "electrical_load_current": electrical_load_current,
        "voltage_drop": voltage_drop,
        "transformer_fault_current": transformer_fault_current,
        "solve_linear_system": solve_linear_system,
        "interpolate_1d": interpolate_1d,
        "find_root": find_root,
        "numeric_summary": numeric_summary,
    }
    fn = dispatch.get(name)
    if fn is None:
        return json.dumps({
            "ok": False,
            "error": f"Unknown calculation '{name}'. Available: {sorted(dispatch)}",
        })
    try:
        res = fn(**params)
        return json.dumps(res.to_dict())
    except Exception as exc:
        return json.dumps({"ok": False, "tool": name, "error": f"{type(exc).__name__}: {exc}"})


TOOLS: list[ToolSpec] = [
    ToolSpec(
        "convert_units",
        "Convert a numeric quantity between compatible SI/US engineering units.",
        {"value": "number", "from_unit": "string", "to_unit": "string"},
        _tool_convert_units,
        read_only=True,
    ),
    ToolSpec(
        "eval_math",
        "Safely evaluate a math expression with optional JSON variables (no exec).",
        {"expression": "string", "variables_json": "string"},
        _tool_eval_math,
        read_only=True,
    ),
    ToolSpec(
        "engineering_calc",
        (
            "Run a unit-safe engineering calculation with provenance. "
            "Available: terzaghi_bearing_capacity, consolidation_settlement, elastic_settlement, "
            "rational_runoff, simply_supported_beam_udl, euler_buckling, aci_rc_beam_flexure, "
            "darcy_weisbach_loss, hazen_williams_loss, equivalent_duct_diameter, hydronic_cooling_load, "
            "lifecycle_cost_npv, electrical_load_current, voltage_drop, transformer_fault_current, "
            "solve_linear_system, interpolate_1d, find_root, numeric_summary."
        ),
        {"calculation": "string", "params_json": "string"},
        _tool_eng_calc,
        read_only=True,
    ),
]

__all__ = [
    "TOOLS",
    "aci_rc_beam_flexure",
    "are_compatible",
    "consolidation_settlement",
    "convert_tool",
    "convert_value",
    "darcy_weisbach_loss",
    "elastic_settlement",
    "electrical_load_current",
    "equivalent_duct_diameter",
    "euler_buckling",
    "eval_expression",
    "find_root",
    "hazen_williams_loss",
    "hydronic_cooling_load",
    "interpolate_1d",
    "lifecycle_cost_npv",
    "numeric_summary",
    "parse_quantity",
    "rational_runoff",
    "simply_supported_beam_udl",
    "solve_linear_system",
    "terzaghi_bearing_capacity",
    "transformer_fault_current",
    "unit_dimension",
    "voltage_drop",
]
