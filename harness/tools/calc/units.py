"""Unit conversion and dimensional compatibility checker.

Uses Pint when installed; otherwise falls back to a comprehensive built-in
SI/US engineering unit table covering all four PLE disciplines.
"""

from __future__ import annotations

import re
from typing import Any

from harness.types import ToolResult

try:
    import pint as _pint

    _UREG: Any = _pint.UnitRegistry()
except ImportError:
    _UREG = None

# Pure-Python fallback: unit -> (dimension_tuple_str, factor_to_SI_base)
# Temperature handled separately via affine conversions.
_UNIT_DEFS: dict[str, tuple[str, float]] = {
    # Length (base: m)
    "m": ("length", 1.0),
    "meter": ("length", 1.0),
    "meters": ("length", 1.0),
    "cm": ("length", 0.01),
    "mm": ("length", 0.001),
    "km": ("length", 1000.0),
    "in": ("length", 0.0254),
    "inch": ("length", 0.0254),
    "inches": ("length", 0.0254),
    "ft": ("length", 0.3048),
    "foot": ("length", 0.3048),
    "feet": ("length", 0.3048),
    "yd": ("length", 0.9144),
    "mi": ("length", 1609.344),
    # Area (base: m^2)
    "m2": ("area", 1.0),
    "m^2": ("area", 1.0),
    "m²": ("area", 1.0),
    "cm2": ("area", 1e-4),
    "cm^2": ("area", 1e-4),
    "mm2": ("area", 1e-6),
    "mm^2": ("area", 1e-6),
    "mm²": ("area", 1e-6),
    "km2": ("area", 1e6),
    "ft2": ("area", 0.09290304),
    "ft^2": ("area", 0.09290304),
    "ft²": ("area", 0.09290304),
    "in2": ("area", 0.00064516),
    "in^2": ("area", 0.00064516),
    "in²": ("area", 0.00064516),
    "acre": ("area", 4046.8564224),
    "acres": ("area", 4046.8564224),
    "ha": ("area", 10000.0),
    "kcmil": ("area", 5.06707479e-7),
    "mcm": ("area", 5.06707479e-7),
    # Volume (base: m^3)
    "m3": ("volume", 1.0),
    "m^3": ("volume", 1.0),
    "m³": ("volume", 1.0),
    "l": ("volume", 0.001),
    "liter": ("volume", 0.001),
    "liters": ("volume", 0.001),
    "ml": ("volume", 1e-6),
    "ft3": ("volume", 0.028316846592),
    "ft^3": ("volume", 0.028316846592),
    "ft³": ("volume", 0.028316846592),
    "in3": ("volume", 1.6387064e-5),
    "in^3": ("volume", 1.6387064e-5),
    "yd3": ("volume", 0.764554857984),
    "gal": ("volume", 0.003785411784),
    "gallon": ("volume", 0.003785411784),
    # Force (base: N)
    "n": ("force", 1.0),
    "kn": ("force", 1e3),
    "mn": ("force", 1e6),
    "lb": ("force", 4.4482216152605),
    "lbf": ("force", 4.4482216152605),
    "kip": ("force", 4448.2216152605),
    "kips": ("force", 4448.2216152605),
    "kgf": ("force", 9.80665),
    # Mass (base: kg)
    "kg": ("mass", 1.0),
    "g": ("mass", 0.001),
    "tonne": ("mass", 1000.0),
    "lbm": ("mass", 0.45359237),
    # Distributed line load (base: N/m)
    "n/m": ("line_load", 1.0),
    "kn/m": ("line_load", 1000.0),
    "lb/ft": ("line_load", 14.5939029372),
    "lbf/ft": ("line_load", 14.5939029372),
    "plf": ("line_load", 14.5939029372),
    "kip/ft": ("line_load", 14593.9029372),
    "klf": ("line_load", 14593.9029372),
    "kip/in": ("line_load", 175126.835246),
    # Pressure / Stress (base: Pa)
    "pa": ("pressure", 1.0),
    "kpa": ("pressure", 1e3),
    "mpa": ("pressure", 1e6),
    "gpa": ("pressure", 1e9),
    "bar": ("pressure", 1e5),
    "n/mm2": ("pressure", 1e6),
    "n/mm²": ("pressure", 1e6),
    "kn/m2": ("pressure", 1e3),
    "kn/m²": ("pressure", 1e3),
    "psi": ("pressure", 6894.757293168),
    "ksi": ("pressure", 6894757.293168),
    "psf": ("pressure", 47.8802589803),
    "ksf": ("pressure", 47880.2589803),
    "in_wg": ("pressure", 248.84),
    "inwg": ("pressure", 248.84),
    "inh2o": ("pressure", 248.84),
    "atm": ("pressure", 101325.0),
    # Unit weight (base: N/m^3)
    "n/m3": ("unit_weight", 1.0),
    "kn/m3": ("unit_weight", 1000.0),
    "kn/m³": ("unit_weight", 1000.0),
    "pcf": ("unit_weight", 157.087463846),
    "lb/ft3": ("unit_weight", 157.087463846),
    "kcf": ("unit_weight", 157087.463846),
    # Density (base: kg/m^3)
    "kg/m3": ("density", 1.0),
    "kg/m³": ("density", 1.0),
    "g/cm3": ("density", 1000.0),
    "lbm/ft3": ("density", 16.01846337),
    # Moment / Torque (base: N*m)
    "n*m": ("moment", 1.0),
    "n-m": ("moment", 1.0),
    "nm": ("moment", 1.0),
    "kn*m": ("moment", 1e3),
    "kn-m": ("moment", 1e3),
    "knm": ("moment", 1e3),
    "kn·m": ("moment", 1e3),
    "lb-ft": ("moment", 1.35581794833),
    "ft-lb": ("moment", 1.35581794833),
    "lbf-ft": ("moment", 1.35581794833),
    "kip-ft": ("moment", 1355.81794833),
    "k-ft": ("moment", 1355.81794833),
    "kip-in": ("moment", 112.984829028),
    # Power / Thermal load (base: W)
    "w": ("power", 1.0),
    "kw": ("power", 1e3),
    "mw": ("power", 1e6),
    "hp": ("power", 745.699871582),
    "btu/h": ("power", 0.29307107),
    "btu/hr": ("power", 0.29307107),
    "mbh": ("power", 293.07107),
    "ton": ("power", 3516.8528421),
    "tr": ("power", 3516.8528421),
    # Energy (base: J)
    "j": ("energy", 1.0),
    "kj": ("energy", 1e3),
    "mj": ("energy", 1e6),
    "kwh": ("energy", 3.6e6),
    "mwh": ("energy", 3.6e9),
    "btu": ("energy", 1055.05585262),
    "therm": ("energy", 1.05505585262e8),
    # Volumetric flow rate (base: m^3/s)
    "m3/s": ("flow", 1.0),
    "m³/s": ("flow", 1.0),
    "m3/h": ("flow", 1.0 / 3600.0),
    "m³/h": ("flow", 1.0 / 3600.0),
    "l/s": ("flow", 0.001),
    "l/min": ("flow", 0.001 / 60.0),
    "lpm": ("flow", 0.001 / 60.0),
    "gpm": ("flow", 0.003785411784 / 60.0),
    "cfm": ("flow", 0.028316846592 / 60.0),
    "cfs": ("flow", 0.028316846592),
    "ft3/s": ("flow", 0.028316846592),
    "ft3/min": ("flow", 0.028316846592 / 60.0),
    # Velocity (base: m/s)
    "m/s": ("velocity", 1.0),
    "ft/s": ("velocity", 0.3048),
    "fps": ("velocity", 0.3048),
    "ft/min": ("velocity", 0.3048 / 60.0),
    "fpm": ("velocity", 0.3048 / 60.0),
    "km/h": ("velocity", 1000.0 / 3600.0),
    "mph": ("velocity", 1609.344 / 3600.0),
    # Angle (base: rad)
    "rad": ("angle", 1.0),
    "deg": ("angle", 3.141592653589793 / 180.0),
    "degree": ("angle", 3.141592653589793 / 180.0),
    "degrees": ("angle", 3.141592653589793 / 180.0),
    "°": ("angle", 3.141592653589793 / 180.0),
    # Electrical
    "v": ("voltage", 1.0),
    "kv": ("voltage", 1e3),
    "mv": ("voltage", 1e-3),
    "a": ("current", 1.0),
    "ka": ("current", 1e3),
    "ma": ("current", 1e-3),
    "va": ("apparent_power", 1.0),
    "kva": ("apparent_power", 1e3),
    "mva": ("apparent_power", 1e6),
    "ohm": ("resistance", 1.0),
    "ohms": ("resistance", 1.0),
    "ω": ("resistance", 1.0),
    "kohm": ("resistance", 1e3),
    "hz": ("frequency", 1.0),
    "khz": ("frequency", 1e3),
}

_TEMP_ALIASES = {
    "c": "C", "°c": "C", "degc": "C", "celsius": "C",
    "f": "F", "°f": "F", "degf": "F", "fahrenheit": "F",
    "k": "K", "kelvin": "K",
}


def _norm_unit(unit: str) -> str:
    u = (unit or "").strip().lower()
    u = u.replace("sq. ", "").replace("sq.", "").replace("in. w.g.", "in_wg").replace("in w.g.", "in_wg")
    u = u.replace("·", "*").replace(" ", "")
    return u.rstrip(".")


def _convert_temp(value: float, src: str, dst: str) -> float:
    if src == dst:
        return value
    if src == "C":
        k = value + 273.15
    elif src == "F":
        k = (value - 32.0) * 5.0 / 9.0 + 273.15
    else:
        k = value
    if dst == "C":
        return k - 273.15
    if dst == "F":
        return (k - 273.15) * 9.0 / 5.0 + 32.0
    return k


def unit_dimension(unit: str) -> str:
    """Return canonical dimension category for a unit string, or 'unknown'."""
    nu = _norm_unit(unit)
    if nu in _TEMP_ALIASES:
        return "temperature"
    if nu in _UNIT_DEFS:
        return _UNIT_DEFS[nu][0]
    if _UREG is not None:
        try:
            q = _UREG.Quantity(1.0, unit)
            return str(q.dimensionality)
        except Exception:
            pass
    return "unknown"


def are_compatible(unit_a: str, unit_b: str) -> bool:
    """Return True if two unit strings measure the same physical dimension."""
    na, nb = _norm_unit(unit_a), _norm_unit(unit_b)
    if na == nb:
        return True
    if na in _TEMP_ALIASES and nb in _TEMP_ALIASES:
        return True
    if na in _UNIT_DEFS and nb in _UNIT_DEFS:
        return _UNIT_DEFS[na][0] == _UNIT_DEFS[nb][0]
    if _UREG is not None:
        try:
            return _UREG.Quantity(1.0, unit_a).is_compatible_with(unit_b)
        except Exception:
            pass
    return False


def convert_value(value: float, from_unit: str, to_unit: str) -> float:
    """Convert a numeric value between compatible engineering units.

    Raises ValueError if units are unknown or dimensionally incompatible.
    """
    src = _norm_unit(from_unit)
    dst = _norm_unit(to_unit)
    if src == dst:
        return float(value)

    if src in _TEMP_ALIASES or dst in _TEMP_ALIASES:
        if src in _TEMP_ALIASES and dst in _TEMP_ALIASES:
            return _convert_temp(float(value), _TEMP_ALIASES[src], _TEMP_ALIASES[dst])
        raise ValueError(f"Incompatible units: '{from_unit}' (temperature) vs '{to_unit}'")

    if src in _UNIT_DEFS and dst in _UNIT_DEFS:
        dim_s, fac_s = _UNIT_DEFS[src]
        dim_d, fac_d = _UNIT_DEFS[dst]
        if dim_s != dim_d:
            raise ValueError(
                f"Incompatible dimensions: '{from_unit}' ({dim_s}) vs '{to_unit}' ({dim_d})"
            )
        return float(value) * fac_s / fac_d

    if _UREG is not None:
        try:
            q = _UREG.Quantity(float(value), from_unit)
            return float(q.to(to_unit).magnitude)
        except Exception as exc:
            raise ValueError(f"Pint conversion error ({from_unit} -> {to_unit}): {exc}") from exc

    raise ValueError(f"Unknown or unsupported unit conversion: '{from_unit}' -> '{to_unit}'")


def parse_quantity(expr: str) -> tuple[float, str]:
    """Parse a string like '12.5 kN/m2' into (12.5, 'kN/m2')."""
    m = re.match(r"^\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*(.+?)\s*$", expr or "")
    if not m:
        raise ValueError(f"Cannot parse quantity: {expr!r}")
    return float(m.group(1)), m.group(2).strip()


def convert_tool(value: float, from_unit: str, to_unit: str) -> ToolResult:
    """Structured ToolResult wrapper around convert_value."""
    try:
        out = convert_value(value, from_unit, to_unit)
        backend = "table" if (_norm_unit(from_unit) in _UNIT_DEFS or _norm_unit(from_unit) in _TEMP_ALIASES) else "pint"
        return ToolResult(
            ok=True,
            tool="convert_units",
            data={
                "input_value": value,
                "from_unit": from_unit,
                "output_value": out,
                "to_unit": to_unit,
                "dimension": unit_dimension(from_unit),
                "backend": backend,
            },
        )
    except ValueError as exc:
        return ToolResult(ok=False, tool="convert_units", error=str(exc))
